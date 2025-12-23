from pydantic import BaseModel
from typing import List, Optional

from pydantic_ai import Agent, FunctionToolset
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.providers.openrouter import OpenRouterProvider
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.builtin_tools import CodeExecutionTool, WebSearchTool
import os
import httpx
from dotenv import load_dotenv
from qdrant_client import QdrantClient
from agent_app.config import (
    OLLAMA_ADDRESS,
    OLLAMA_EMBED_MODEL,
    QDRANT_API_KEY,
    QDRANT_HTTP_URL,
    KUZU_API_URL,
)
from .prompt import agent_prompt

load_dotenv()

# Global Qdrant client (HTTP) for semantic search
qdrant_client = QdrantClient(url=QDRANT_HTTP_URL, api_key=QDRANT_API_KEY)


async def embed_text_ollama(text: str) -> List[float]:
    """Get an embedding from Ollama's embeddings API."""

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            # Prefer the modern /api/embed endpoint, which returns an "embeddings" list.
            resp = await client.post(
                f"{OLLAMA_ADDRESS}/api/embed",
                json={
                    "model": OLLAMA_EMBED_MODEL,
                    "input": text,
                },
            )
            resp.raise_for_status()
            data = resp.json()

        # /api/embed -> { "embeddings": [[...]] }
        embeddings = data.get("embeddings")
        if isinstance(embeddings, list) and embeddings:
            vector = embeddings[0]
        else:
            # Fallback: older /api/embeddings -> { "embedding": [...] }
            vector = data.get("embedding", [])

        if not isinstance(vector, list) or len(vector) == 0:
            raise RuntimeError("Failed to get non-empty embedding vector from Ollama.")

        return vector
    except Exception as exc:  # pragma: no cover - defensive path
        # Log and let callers decide how to degrade gracefully.
        print(f"embed_text_ollama failed: {exc}")
        return []

async def semantic_search(query: str, limit: int = 5):
    """
    Search the Qdrant Vector database to retrieve unstructured insights, qualitative data, 
    and semantic context regarding any operations or data.

    Use this tool when the user's query is conceptual, trend-oriented, or requires 
    understanding the "why" behind the data. It is ideal for finding information that 
    does not fit into a rigid table structure, such as metadata notes, customer sentiment, 
    report descriptions, or historical performance narratives.

    Args:
        query (str): A natural language search string. For best results, rephrase the 
            user's input into a descriptive statement (e.g., instead of "Q4 issues", 
            use "Issues affecting delivery and returns in the fourth quarter").
        limit (int, optional): The maximum number of relevant document chunks to 
            retrieve. Defaults to 5. Use a higher limit for complex analytical 
            summaries.

    Returns:
        List[Dict]: A list of objects containing:
            - content (str): The retrieved text snippet or metadata.
            - metadata (dict): Original file references, such as dashboard page names, 
              timestamps, or category tags.
            - score (float): The similarity confidence score (0.0 to 1.0).
    """

    try:
        vector = await embed_text_ollama(query)
        if not vector:
            return []
    except Exception as exc:  # pragma: no cover - defensive path
        print(f"semantic_search embedding error: {exc}")
        return []
    # Use Qdrant's HTTP API directly for maximum compatibility across client versions
    headers: dict[str, str] = {}
    if QDRANT_API_KEY:
        headers["api-key"] = QDRANT_API_KEY

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{QDRANT_HTTP_URL}/collections/pbix_embeddings/points/search",
                headers=headers or None,
                json={
                    # Use Qdrant's NamedVectorStruct format. CocoIndex configured the
                    # vector index on the "embedding" field, so we reference it by name.
                    "vector": {"name": "embedding", "vector": vector},
                    "limit": limit,
                    "with_payload": True,
                },
            )
            resp.raise_for_status()
            data = resp.json()

        raw_results = data.get("result", []) or []
        score_threshold = 0.3
        structured_results = []

        for point in raw_results:
            score = point.get("score", 0.0)
            if score is None or score < score_threshold:
                continue

            payload = point.get("payload") or {}
            content = payload.get("text", "")

            # Preserve key metadata fields and any additional payload.
            metadata = {
                "filename": payload.get("filename"),
                "location": payload.get("location"),
            }
            for k, v in payload.items():
                if k not in ("text", "filename", "location"):
                    metadata[k] = v

            structured_results.append(
                {
                    "content": content,
                    "metadata": metadata,
                    "score": float(score),
                }
            )

        return structured_results
    except httpx.HTTPError as exc:  # pragma: no cover - defensive path
        detail = f"Qdrant search HTTP error: {exc}"
        print(detail)
        return []
    except Exception as exc:  # pragma: no cover - defensive path
        print(f"Qdrant search unexpected error: {exc}")
        return []


async def query_graph_db(query: str, params: Optional[dict] = None):
    """Query the Kuzu graph database via its /cypher HTTP endpoint.

    Use this tool when you need:
    - Entity relationships and paths (how business entities or KPIs connect).
    - Structural views of the model (neighbors of an Entity node, relationship types).
    - Quantitative rollups that are easier to express in Cypher over the graph.

    Args:
        query: Cypher query string to execute against Kuzu.
        params: Optional dictionary of parameters for the Cypher query.

    Returns:
        A list of row dictionaries as returned by the Kuzu API, with each key in the
        row corresponding to a returned column (node / relationship / scalar).

    Example:
        CocoIndex created this graph with:
        - Nodes labeled "Entity" and a primary key field "value".
        - Relationships of type "RELATIONSHIP" between Entity nodes.

        To get all entities directly connected to a given business entity name,
        use a query like:

            query = (
                "MATCH (e:Entity {value: $name})-[:RELATIONSHIP]-(n:Entity) "
                "RETURN e AS source, n AS neighbor"
            )
            params = {"name": "SalesFact"}
            rows = await query_graph_db(query, params)

        Each row will then have keys such as "source" and "neighbor" pointing to
        node objects with properties like "value", "_label", and "_id".
    """

    payload = {"query": query, "params": params or {}}

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{KUZU_API_URL}/cypher", json=payload)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as exc:  # pragma: no cover - defensive path
        print(f"query_graph_db HTTP error: {exc}")
        return []
    except Exception as exc:  # pragma: no cover - defensive path
        print(f"query_graph_db unexpected error: {exc}")
        return []

    rows = data.get("rows", []) or []
    # Return rows as-is so the agent can reason over nodes/relationships generically.
    return rows


rag_db_toolset = FunctionToolset(tools=[semantic_search, query_graph_db])

# PydanticAI agent using the OpenRouter provider
model = OpenRouterModel(
    'x-ai/grok-4.1-fast',
    provider=OpenRouterProvider(api_key=os.getenv("OPENROUTER_API_KEY")),
)

ollama_model = OpenAIChatModel(
    model_name='qwen3:4b',
    provider=OllamaProvider(base_url='http://16.170.225.223:11434/v1'),  
)

agent = Agent(
    model,
    system_prompt=agent_prompt,
    retries=5,
    output_retries=5,
    model_settings = {
        "max_tokens": 70000,
        "temperature": 0.7,
        "parallel_tool_calls": True,
    },
    toolsets=[rag_db_toolset]
)


app = agent.to_web()