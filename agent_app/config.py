import os
from dotenv import load_dotenv

load_dotenv()

# Qdrant HTTP URL for search (matches your local Docker setup)
QDRANT_HTTP_URL: str = os.getenv("QDRANT_HTTP_URL", "http://localhost:6333")
QDRANT_API_KEY: str | None = os.getenv("QDRANT_API_KEY") or None

# Ollama configuration
OLLAMA_ADDRESS: str = os.getenv("OLLAMA_ADDRESS", "http://localhost:11434")
OLLAMA_EMBED_MODEL: str = os.getenv("AGENT_EMBED_MODEL", os.getenv("COCOINDEX_EMBED_MODEL", "nomic-embed-text"))
OLLAMA_CHAT_MODEL: str = os.getenv("AGENT_CHAT_MODEL", os.getenv("COCOINDEX_LLM_MODEL", "llama3.1"))

# Kuzu API URL (not yet used for querying, but kept for future graph tools)
KUZU_API_URL: str = os.getenv("KUZU_API_URL", "http://localhost:8123")
