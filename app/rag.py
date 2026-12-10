"""RAG: PDF -> chunks -> embeddings -> ChromaDB. Har user ki apni collection.
Embeddings: Chroma ka built-in model (all-MiniLM-L6-v2), koi API key nahi chahiye."""
import os, io, uuid
import chromadb
from pypdf import PdfReader
from .config import DATA_DIR, MAX_DISTANCE

_client = chromadb.PersistentClient(path=os.path.join(DATA_DIR, "chroma"))

CHUNK_SIZE = 900
OVERLAP = 150


def _collection(user_id: int):
    # Multi-tenancy: har user ki alag collection
    return _client.get_or_create_collection(f"user_{user_id}", metadata={"hnsw:space": "cosine"})


def extract_pages(filename: str, data: bytes):
    """Returns list of (page_number, text)."""
    if filename.lower().endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data))
        return [(i + 1, (p.extract_text() or "")) for i, p in enumerate(reader.pages)]
    text = data.decode("utf-8", errors="ignore")
    return [(1, text)]


def _split(text: str):
    text = " ".join(text.split())
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start:start + CHUNK_SIZE])
        start += CHUNK_SIZE - OVERLAP
    return [c for c in chunks if len(c.strip()) > 40]


def add_document(user_id: int, filename: str, data: bytes) -> int:
    pages = extract_pages(filename, data)
    docs, metas, ids = [], [], []
    for page_no, text in pages:
        for chunk in _split(text):
            docs.append(chunk)
            metas.append({"source": filename, "page": page_no})
            ids.append(str(uuid.uuid4()))
    if not docs:
        return 0
    col = _collection(user_id)
    col.delete(where={"source": filename})          # re-upload = replace
    for i in range(0, len(docs), 100):               # batch insert
        col.add(documents=docs[i:i+100], metadatas=metas[i:i+100], ids=ids[i:i+100])
    return len(docs)


def search(user_id: int, query: str, k: int = 5):
    col = _collection(user_id)
    if col.count() == 0:
        return []
    res = col.query(query_texts=[query], n_results=min(k, col.count()))
    out = []
    for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        if dist <= MAX_DISTANCE:
            out.append({"text": text, "source": meta["source"], "page": meta["page"],
                        "score": round(1 - dist, 3)})
    return out


def delete_document(user_id: int, filename: str):
    _collection(user_id).delete(where={"source": filename})
