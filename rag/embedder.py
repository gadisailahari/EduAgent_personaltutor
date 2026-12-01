import os
import pickle
import shutil
import numpy as np
from typing import List

_model = None


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model


def _paths(index_dir: str):
    return os.path.join(index_dir, "index.faiss"), os.path.join(index_dir, "documents.pkl")


def build_index(documents: List, index_dir: str):
    import faiss
    index_file, docs_file = _paths(index_dir)
    if not documents:
        clear_index(index_dir)
        return None, []
    os.makedirs(index_dir, exist_ok=True)
    texts = [doc.page_content for doc in documents]
    embeddings = np.array(get_model().encode(texts, show_progress_bar=True)).astype("float32")
    index = faiss.IndexFlatL2(embeddings.shape[1])
    index.add(embeddings)
    faiss.write_index(index, index_file)
    with open(docs_file, "wb") as f:
        pickle.dump(documents, f)
    print(f"Index built in {index_dir} with {len(documents)} chunks.")
    return index, documents


def load_index(index_dir: str):
    import faiss
    index_file, docs_file = _paths(index_dir)
    if not (os.path.exists(index_file) and os.path.exists(docs_file)):
        return None, []
    index = faiss.read_index(index_file)
    with open(docs_file, "rb") as f:
        documents = pickle.load(f)
    return index, documents


def clear_index(index_dir: str):
    if os.path.isdir(index_dir):
        shutil.rmtree(index_dir, ignore_errors=True)


def embed_text(text: str) -> np.ndarray:
    return np.array(get_model().encode([text])).astype("float32")
