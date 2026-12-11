"""Local ChromaDB vector store with SentenceTransformer embeddings."""

import os
import re
import time
import chromadb
from sentence_transformers import SentenceTransformer

try:
    from ..config import CHROMA_DB_PATH
except ImportError:
    from config import CHROMA_DB_PATH

os.makedirs(CHROMA_DB_PATH, exist_ok=True)

print("[vector_store] Loading embedding model...", flush=True)
_embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
print("[vector_store] Embedding model ready ✓", flush=True)

_chroma_client = chromadb.PersistentClient(path=CHROMA_DB_PATH)

UPSERT_BATCH_SIZE = 500
MAX_EMBED_CHARS = 8000


def _sanitize_collection_name(api_name: str) -> str:
    """Normalize an API name into a valid ChromaDB collection name (3-63 chars)."""
    if not api_name:
        return "default-api"
    cleaned = re.sub(r"[^a-zA-Z0-9-]", "-", api_name)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-").lower()
    cleaned = cleaned[:63]
    if len(cleaned) < 3:
        cleaned = (cleaned + "---")[:3]
    return cleaned


def store_document_chunks(chunks: list[str], api_name: str, source_filename: str) -> int:
    """Encode and store document chunks in the local ChromaDB collection."""
    valid_chunks = [chunk.strip() for chunk in chunks if chunk and chunk.strip()]
    if not valid_chunks:
        return 0

    collection = _chroma_client.get_or_create_collection(
        name=_sanitize_collection_name(api_name),
        metadata={"hnsw:space": "cosine"},
    )
    timestamp = str(int(time.time()))

    truncated_texts = [chunk[:MAX_EMBED_CHARS] for chunk in valid_chunks]
    embeddings = _embedding_model.encode(truncated_texts).tolist()

    chunk_ids = [f"{source_filename}_{timestamp}_{index}" for index in range(len(valid_chunks))]
    metadatas = [
        {"source_file": source_filename, "api_name": api_name, "chunk_index": index}
        for index in range(len(valid_chunks))
    ]

    for start in range(0, len(valid_chunks), UPSERT_BATCH_SIZE):
        end = start + UPSERT_BATCH_SIZE
        collection.upsert(
            ids=chunk_ids[start:end],
            embeddings=embeddings[start:end],
            documents=valid_chunks[start:end],
            metadatas=metadatas[start:end],
        )

    return len(valid_chunks)


def find_relevant_chunks(question: str, api_name: str, how_many: int = 3) -> list[str]:
    """Retrieve the top matching documentation chunks using cosine similarity."""
    try:
        collection = _chroma_client.get_collection(name=_sanitize_collection_name(api_name))
    except Exception:
        return []

    total_docs = collection.count()
    if total_docs == 0:
        return []

    query_embedding = _embedding_model.encode(question[:MAX_EMBED_CHARS]).tolist()
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(how_many, total_docs),
        include=["documents"],
    )
    return results["documents"][0] if results.get("documents") else []


def get_all_api_names() -> list[str]:
    """Return sorted names of all indexed APIs that contain at least one document."""
    api_names = []
    for collection in _chroma_client.list_collections():
        collection_name = getattr(collection, "name", str(collection))
        if collection_name in ("def", "default", "default-api"):
            continue
        try:
            if collection.count() > 0:
                api_names.append(collection_name)
        except Exception:
            api_names.append(collection_name)
    return sorted(api_names)
