"""
Search a module's notes. Each module has its own FAISS index, cached in memory.
"""
import os
from typing import List
from rag.embedder import load_index, embed_text, build_index
from rag.loader import load_module_documents
from memory.long_term_db import get_module

NO_NOTES = "No relevant notes found for this topic."
_cache = {}  # module_id -> (index, documents)

# Squared L2 distance on normalized MiniLM embeddings (0 = identical, 4 = opposite).
# 1.5 roughly means cosine similarity > 0.25.
MAX_DISTANCE = 1.5


def invalidate(module_id: str = None):
    if module_id is None:
        _cache.clear()
    else:
        _cache.pop(module_id, None)


def get_retriever(module_id: str):
    if module_id in _cache:
        return _cache[module_id]
    module = get_module(module_id)
    if not module:
        return None, []
    index, documents = load_index(module["index_dir"])
    if index is None:
        docs = load_module_documents(module["notes_dir"])
        if docs:
            index, documents = build_index(docs, module["index_dir"])
    _cache[module_id] = (index, documents)
    return index, documents


def module_has_notes(module_id: str) -> bool:
    module = get_module(module_id)
    return bool(module and os.path.isdir(module["notes_dir"]) and os.listdir(module["notes_dir"]))


def retrieve(query: str, module_id: str, top_k: int = 3) -> List[str]:
    try:
        index, documents = get_retriever(module_id)
    except Exception as e:
        print(f"Retriever error: {e}")
        return [NO_NOTES]
    if index is None or not documents:
        return [NO_NOTES]
    distances, indices = index.search(embed_text(query), min(top_k, len(documents)))
    results = []
    for dist, idx in zip(distances[0], indices[0]):
        if 0 <= idx < len(documents) and dist < MAX_DISTANCE:
            doc = documents[idx]
            results.append(f"[Source: {doc.metadata.get('source', 'notes')}]\n{doc.page_content}")
    return results or [NO_NOTES]
