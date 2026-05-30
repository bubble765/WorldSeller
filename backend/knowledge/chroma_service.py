"""
ChromaDB service for WorldSeller knowledge base.
- Indexes five-country knowledge base MD files into ChromaDB
- Provides semantic search filtered by market
- Idempotent: safe to call init_chroma() and index_knowledge_base() multiple times
"""

import os
import re
import hashlib
import logging
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings

from backend.config import settings

logger = logging.getLogger(__name__)

COLLECTION_NAME = "worldseller_knowledge"
MARKETS = ["us", "japan", "france", "germany", "gcc"]
MARKET_MAP = {
    "us": "us",
    "japan": "japan",
    "france": "france",
    "germany": "germany",
    "gcc": "gcc",
}


def _get_chroma_client() -> chromadb.PersistentClient:
    """Return a persistent ChromaDB client."""
    persist_dir = settings.CHROMA_PERSIST_DIR
    os.makedirs(persist_dir, exist_ok=True)
    return chromadb.PersistentClient(
        path=persist_dir,
        settings=ChromaSettings(anonymized_telemetry=False),
    )


def _split_by_h2(text: str, market: str) -> list[dict]:
    """
    Split MD text by ## headings into chunks of ~200 tokens.
    Each chunk retains the heading as context prefix.
    Returns list of {id, text, metadata}.
    """
    chunks = []
    sections = re.split(r"(?m)^##\s+", text)

    for section in sections:
        if not section.strip():
            continue
        lines = section.strip().split("\n", 1)
        heading = lines[0].strip() if lines else "intro"
        body = lines[1].strip() if len(lines) > 1 else ""

        # Further split body if it's too long (>800 chars ≈ 200 tokens)
        if len(body) <= 800:
            sub_chunks = [body] if body else [heading]
        else:
            # Split on blank lines for sub-chunking
            paragraphs = re.split(r"\n{2,}", body)
            sub_chunks = []
            current = ""
            for para in paragraphs:
                if len(current) + len(para) < 800:
                    current = (current + "\n\n" + para).strip()
                else:
                    if current:
                        sub_chunks.append(current)
                    current = para
            if current:
                sub_chunks.append(current)

        for i, chunk in enumerate(sub_chunks):
            full_text = f"## {heading}\n{chunk}".strip()
            chunk_id = hashlib.md5(f"{market}:{heading}:{i}:{chunk[:50]}".encode()).hexdigest()
            chunks.append({
                "id": chunk_id,
                "text": full_text,
                "metadata": {"market": market, "heading": heading, "chunk_index": i},
            })

    return chunks


async def init_chroma() -> chromadb.PersistentClient:
    """Initialize ChromaDB client and ensure collection exists."""
    client = _get_chroma_client()
    # get_or_create is idempotent
    client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )
    logger.info("ChromaDB collection '%s' ready.", COLLECTION_NAME)
    return client


async def index_knowledge_base(client: chromadb.PersistentClient) -> None:
    """
    Read all data/knowledge_base/*.md files and index into ChromaDB.
    Idempotent: uses content-hash IDs so re-indexing is a no-op.
    """
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    kb_dir = Path(settings.KNOWLEDGE_BASE_DIR)
    indexed_count = 0

    for market in MARKETS:
        md_file = kb_dir / f"{market}.md"
        if not md_file.exists():
            logger.warning("Knowledge base file not found: %s", md_file)
            continue

        text = md_file.read_text(encoding="utf-8")
        chunks = _split_by_h2(text, market)

        if not chunks:
            logger.warning("No chunks extracted from %s", md_file)
            continue

        # Check which IDs already exist (idempotent)
        existing = collection.get(ids=[c["id"] for c in chunks])
        existing_ids = set(existing["ids"])

        new_chunks = [c for c in chunks if c["id"] not in existing_ids]
        if not new_chunks:
            logger.info("[%s] All %d chunks already indexed.", market, len(chunks))
            continue

        collection.add(
            ids=[c["id"] for c in new_chunks],
            documents=[c["text"] for c in new_chunks],
            metadatas=[c["metadata"] for c in new_chunks],
        )
        indexed_count += len(new_chunks)
        logger.info("[%s] Indexed %d new chunks.", market, len(new_chunks))

    logger.info("Knowledge base indexing complete. Total new chunks: %d", indexed_count)


async def semantic_search(
    client: chromadb.PersistentClient,
    query: str,
    market: str,
    top_k: int = 3,
) -> list[str]:
    """
    Search knowledge base for a market.
    Returns list of top_k text chunks (strings), most relevant first.
    """
    collection = client.get_collection(name=COLLECTION_NAME)

    results = collection.query(
        query_texts=[query],
        n_results=top_k,
        where={"market": market},
    )

    docs = results.get("documents", [[]])[0]
    return docs
