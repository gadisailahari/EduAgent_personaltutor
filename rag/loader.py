"""
Load a module's study notes and split them into chunks for the search index.
Supported: .txt, .md, .pdf, .docx
"""
import os
from typing import List

try:
    from langchain_core.documents import Document
except ImportError:  # minimal stand-in so the loader still works without langchain
    class Document:
        def __init__(self, page_content: str, metadata: dict = None):
            self.page_content = page_content
            self.metadata = metadata or {}

SUPPORTED_EXTENSIONS = (".txt", ".md", ".pdf", ".docx")

# Legacy default (sample Python module)
NOTES_DIR = os.path.join(os.path.dirname(__file__), "..", "knowledge_base", "notes")


def _split(text: str, chunk_size: int = 800, overlap: int = 100) -> List[str]:
    try:
        from langchain_text_splitters import RecursiveCharacterTextSplitter
        return RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=overlap).split_text(text)
    except ImportError:
        chunks, start = [], 0
        while start < len(text):
            chunks.append(text[start:start + chunk_size])
            start += chunk_size - overlap
        return [c for c in chunks if c.strip()]


def read_file_text(filepath: str) -> str:
    ext = os.path.splitext(filepath)[1].lower()
    if ext in (".txt", ".md"):
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(filepath)
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if ext == ".docx":
        import docx
        d = docx.Document(filepath)
        parts = [p.text for p in d.paragraphs]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts)
    return ""


def load_module_documents(notes_dir: str) -> List[Document]:
    documents = []
    if not os.path.isdir(notes_dir):
        return documents
    for filename in sorted(os.listdir(notes_dir)):
        if not filename.lower().endswith(SUPPORTED_EXTENSIONS):
            continue
        try:
            text = read_file_text(os.path.join(notes_dir, filename))
        except Exception as e:
            print(f"Error reading {filename}: {e}")
            continue
        topic = os.path.splitext(filename)[0].replace("_", " ")
        for i, chunk in enumerate(_split(text)):
            documents.append(Document(page_content=chunk,
                                      metadata={"source": filename, "topic": topic, "chunk": i}))
    print(f"Loaded {len(documents)} chunks from {notes_dir}.")
    return documents


def load_text_files() -> List[Document]:
    """Backward-compatible: load the sample module's notes."""
    return load_module_documents(NOTES_DIR)
