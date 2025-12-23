import os
from dotenv import load_dotenv

load_dotenv()

# Qdrant configuration
QDRANT_GRPC_URL: str = os.getenv("QDRANT_GRPC_URL", "http://localhost:6334")
QDRANT_API_KEY: str | None = os.getenv("QDRANT_API_KEY") or None

# Kuzu configuration (graph database)
KUZU_API_URL: str = os.getenv("KUZU_API_URL", "http://localhost:8123")

# PBIX configuration
PBIX_PATH: str = os.getenv(
    "PBIX_PATH",
    "/home/elt/Desktop/Data_Analyzer/Amazon_sales_dashboard.pbix",
)
PBIX_DOCS_DIR: str = os.getenv(
    "PBIX_DOCS_DIR",
    os.path.join(os.path.dirname(PBIX_PATH), "pbix_docs"),
)

