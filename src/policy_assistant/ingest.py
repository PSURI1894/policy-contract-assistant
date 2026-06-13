"""Ingest the policy & contract PDFs into a local Chroma vector store.

Pipeline: read every PDF in ``data/raw/policies`` -> one document per page (carrying
``title`` / ``source`` / ``page`` metadata) -> chunk -> tag each chunk with its best-effort
clause/section label -> embed locally with fastembed -> persist to Chroma.

Unlike a docs scraper, this fetches nothing: the corpus PDFs are committed to the repo,
so ingestion is fully offline and reproducible (see ``data/raw/policies/SOURCES.md``).

Run with:  uv run python -m policy_assistant.ingest [--force]
"""

import argparse
import os
import re
import shutil
import stat
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

from policy_assistant.config import Settings, get_settings

# Acronyms that should stay upper-cased when prettifying a filename into a title.
_ACRONYMS = {"gdpr", "nda", "csa", "dpa", "eu", "msa", "sla", "baa", "ccpa"}

# Best-effort clause/section detection, in rough precision order:
#   explicit references — Article 33, Section 4.2, Clause 8.1(d), § 7
#   dotted clause numbers followed by a capitalised heading word — "4.2 Invoicing"
_SECTION_RE = re.compile(
    r"(?:(?:Article|Section|Clause)\s+\d+[A-Za-z0-9.()\-]*)"
    r"|(?:§\s*\d+[A-Za-z0-9.()\-]*)"
    r"|(?:\b\d+(?:\.\d+){1,3}\b(?=\s+[A-Z]))",
    re.IGNORECASE,
)
_WS_RE = re.compile(r"\s+")


def _force_rmtree(path: Path) -> None:
    """rmtree that also removes read-only files (e.g. Chroma's sqlite on Windows)."""

    def on_error(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)

    shutil.rmtree(path, onexc=on_error)


def prettify_title(stem: str) -> str:
    """Turn a filename stem into a human-readable document title."""
    words = re.split(r"[_\-\s]+", stem.strip())
    out = [w.upper() if w.lower() in _ACRONYMS else w.capitalize() for w in words if w]
    return " ".join(out) or stem


def detect_section(text: str) -> str | None:
    """Return the clause/section label a chunk most likely belongs to (best effort).

    Uses the *last* heading-like token in the chunk — chunks are split mid-document, so
    the most recent heading before the chunk's tail is the closest enclosing section.
    Returns None when nothing matches, in which case citations fall back to page only.
    """
    # Drop date-like false positives (e.g. the GDPR's "4.5.2016" publication date)
    # by rejecting any candidate that contains a 4-digit run.
    matches = [m for m in _SECTION_RE.findall(text) if not re.search(r"\d{4}", m)]
    if not matches:
        return None
    return _WS_RE.sub(" ", matches[-1]).strip()


def load_documents(docs_dir: Path) -> list[Document]:
    """Load every PDF page as a Document with title/source/page metadata."""
    documents: list[Document] = []
    for path in sorted(docs_dir.glob("*.pdf")):
        title = prettify_title(path.stem)
        reader = PdfReader(str(path))
        for page_number, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if not text:
                continue
            documents.append(
                Document(
                    page_content=text,
                    metadata={"title": title, "source": path.name, "page": page_number},
                )
            )
    return documents


def chunk_documents(documents: list[Document], chunk_size: int = 1200, chunk_overlap: int = 150) -> list[Document]:
    """Split pages into overlapping chunks, preserving page metadata and tagging each
    chunk with its best-effort clause/section label."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        add_start_index=True,
    )
    chunks = splitter.split_documents(documents)
    for chunk in chunks:
        section = detect_section(chunk.page_content)
        if section:
            chunk.metadata["section"] = section
    return chunks


def build_vectorstore(chunks: list[Document], settings: Settings) -> int:
    # Imported here so chunking stays testable without the embedding model.
    from policy_assistant.vectorstore import get_vectorstore

    if settings.chroma_dir.exists():
        _force_rmtree(settings.chroma_dir)
    vectorstore = get_vectorstore(settings)
    batch_size = 64
    for start in range(0, len(chunks), batch_size):
        vectorstore.add_documents(chunks[start : start + batch_size])
    return len(chunks)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Rebuild the index from scratch.")
    parser.parse_args()

    settings = get_settings()
    documents = load_documents(settings.docs_dir)
    titles = sorted({d.metadata["title"] for d in documents})
    print(f"Loaded {len(documents)} pages from {len(titles)} documents: {', '.join(titles)}")
    chunks = chunk_documents(documents)
    tagged = sum("section" in c.metadata for c in chunks)
    print(f"Split into {len(chunks)} chunks ({tagged} tagged with a section/clause)")
    count = build_vectorstore(chunks, settings)
    print(f"Indexed {count} chunks into Chroma at {settings.chroma_dir}")


if __name__ == "__main__":
    main()
