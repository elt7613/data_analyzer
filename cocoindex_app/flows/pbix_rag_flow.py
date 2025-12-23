from __future__ import annotations

import dataclasses
import os

import cocoindex

from cocoindex_app.config import (
    PBIX_DOCS_DIR,
    QDRANT_API_KEY,
    QDRANT_GRPC_URL,
    KUZU_API_URL,
)


@dataclasses.dataclass
class DocumentSummary:
    title: str
    summary: str


@dataclasses.dataclass
class Relationship:
    """Relationship triple for the PBIX domain.

    subject: business/entity term (e.g. "Sales", "Customer", "SalesFact").
    predicate: relation (e.g. "uses", "joins", "calculates").
    object: related term.
    """

    subject: str
    predicate: str
    object: str


@cocoindex.flow_def(name="PbixRagFlow")
def pbix_rag_flow(flow_builder: cocoindex.FlowBuilder, data_scope: cocoindex.DataScope) -> None:
    """CocoIndex flow to build a RAG index + knowledge graph from PBIX-derived docs.

    Assumes markdown docs have been generated from the PBIX model into PBIX_DOCS_DIR
    (see cocoindex_app.ingestion.pbix_to_markdown).
    """

    # ------------------------------------------------------------------
    # Sources and collectors
    # ------------------------------------------------------------------
    data_scope["documents"] = flow_builder.add_source(
        cocoindex.sources.LocalFile(
            path=PBIX_DOCS_DIR,
            included_patterns=["*.md"],
        )
    )

    doc_embeddings = data_scope.add_collector()
    document_node = data_scope.add_collector()
    entity_relationship = data_scope.add_collector()
    entity_mention = data_scope.add_collector()

    # ------------------------------------------------------------------
    # Per-document processing: chunk, embed, summarize, extract relationships
    # ------------------------------------------------------------------
    with data_scope["documents"].row() as doc:
        # Chunk markdown content
        doc["chunks"] = doc["content"].transform(
            cocoindex.functions.SplitRecursively(),
            language="markdown",
            chunk_size=2000,
            chunk_overlap=500,
        )

        # Embed each chunk with Ollama and collect into the vector index collector
        with doc["chunks"].row() as chunk:
            chunk["embedding"] = chunk["text"].transform(
                cocoindex.functions.EmbedText(
                    api_type=cocoindex.LlmApiType.OLLAMA,
                    model=os.getenv("COCOINDEX_EMBED_MODEL", "nomic-embed-text"),
                    address=os.getenv("OLLAMA_ADDRESS", "http://localhost:11434"),
                )
            )

            doc_embeddings.collect(
                id=cocoindex.GeneratedField.UUID,
                filename=doc["filename"],
                location=chunk["location"],
                text=chunk["text"],
                embedding=chunk["embedding"],
            )

        # LLM-based document summary for Document nodes in Neo4j
        llm_model = os.getenv("COCOINDEX_LLM_MODEL", "google/gemini-2.5-flash-lite")

        doc["summary"] = doc["content"].transform(
            cocoindex.functions.ExtractByLlm(
                llm_spec=cocoindex.LlmSpec(
                    api_type=cocoindex.LlmApiType.OPEN_ROUTER,
                    model=llm_model,
                ),
                output_type=DocumentSummary,
                instruction=(
                    "Summarize this PBIX-derived document. "
                    "Provide a short, descriptive title and a concise summary "
                    "focused on business meaning (metrics, dimensions, tables, KPIs)."
                ),
            )
        )

        document_node.collect(
            filename=doc["filename"],
            title=doc["summary"]["title"],
            summary=doc["summary"]["summary"],
        )

        # LLM-based relationship extraction for the knowledge graph
        doc["relationships"] = doc["content"].transform(
            cocoindex.functions.ExtractByLlm(
                llm_spec=cocoindex.LlmSpec(
                    api_type=cocoindex.LlmApiType.OPEN_ROUTER,
                    model=llm_model,
                ),
                output_type=list[Relationship],
                instruction=(
                    "From this PBIX-derived documentation, extract subject-predicate-object "
                    "relationships between business entities, metrics, dimensions, and tables. "
                    "Examples: 'SalesFact uses DateDimension', 'Measure TotalSales calculates "
                    "sum of SalesAmount'. Focus on conceptual relationships."
                ),
            )
        )

        with doc["relationships"].row() as relationship:
            # Relationship between two entities
            entity_relationship.collect(
                id=cocoindex.GeneratedField.UUID,
                subject=relationship["subject"],
                object=relationship["object"],
                predicate=relationship["predicate"],
            )

            # Entity mentions in a specific document
            entity_mention.collect(
                id=cocoindex.GeneratedField.UUID,
                entity=relationship["subject"],
                filename=doc["filename"],
            )
            entity_mention.collect(
                id=cocoindex.GeneratedField.UUID,
                entity=relationship["object"],
                filename=doc["filename"],
            )

    # ------------------------------------------------------------------
    # Export: vector index in Qdrant
    # ------------------------------------------------------------------
    qdrant_conn_spec = cocoindex.add_auth_entry(
        "QdrantConnection",
        cocoindex.storages.QdrantConnection(
            grpc_url=QDRANT_GRPC_URL,
            api_key=QDRANT_API_KEY,
        ),
    )

    qdrant_storage = cocoindex.storages.Qdrant(
        collection_name="pbix_embeddings",
        connection=qdrant_conn_spec,
    )

    doc_embeddings.export(
        "pbix_doc_embeddings",
        qdrant_storage,
        primary_key_fields=["id"],
        vector_indexes=[
            cocoindex.VectorIndexDef(
                field_name="embedding",
                metric=cocoindex.VectorSimilarityMetric.COSINE_SIMILARITY,
            )
        ],
        setup_by_user=False,
    )

    # ------------------------------------------------------------------
    # Export: knowledge graph in Kuzu
    # ------------------------------------------------------------------
    kuzu_conn_spec = cocoindex.add_auth_entry(
        "KuzuConnection",
        cocoindex.storages.KuzuConnection(
            api_server_url=KUZU_API_URL,
        ),
    )

    # Declare Entity nodes for Kuzu so relationships can reference them
    flow_builder.declare(
        cocoindex.storages.KuzuDeclaration(
            connection=kuzu_conn_spec,
            nodes_label="Entity",
            primary_key_fields=["value"],
        )
    )

    # Entity-to-entity relationships only
    entity_relationship.export(
        "pbix_entity_relationship",
        cocoindex.storages.Kuzu(
            connection=kuzu_conn_spec,
            mapping=cocoindex.storages.Relationships(
                rel_type="RELATIONSHIP",
                source=cocoindex.storages.NodeFromFields(
                    label="Entity",
                    fields=[
                        cocoindex.storages.TargetFieldMapping(
                            source="subject",
                            target="value",
                        )
                    ],
                ),
                target=cocoindex.storages.NodeFromFields(
                    label="Entity",
                    fields=[
                        cocoindex.storages.TargetFieldMapping(
                            source="object",
                            target="value",
                        )
                    ],
                ),
            ),
        ),
        primary_key_fields=["id"],
    )

    # # Legacy Neo4j auth entry (no exports) so CocoIndex can clean up prior Neo4j targets
    # _ = cocoindex.add_auth_entry(
    #     "Neo4jConnection",
    #     cocoindex.storages.Neo4jConnection(
    #         uri=os.getenv("NEO4J_URI", "bolt://31.97.60.222:7687"),
    #         user=os.getenv("NEO4J_USER", "neo4j"),
    #         password=os.getenv("NEO4J_PASSWORD", "neo4jpassword"),
    #     ),
    # )
