from __future__ import annotations

from cocoindex_app.ingestion.pbix_to_markdown import generate_markdown_from_pbix

# Import the flow definition so CocoIndex CLI can discover it
from cocoindex_app.flows import pbix_rag_flow  # noqa: F401


if __name__ == "__main__":
    # Convenience entry point: generate markdown docs from PBIX
    generate_markdown_from_pbix()
    print("Generated markdown docs from PBIX. Now run: cocoindex update main")
