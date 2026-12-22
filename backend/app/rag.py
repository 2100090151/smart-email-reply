"""Knowledge base: split documents, index them, and search them for one user."""
import io
import math
import re
from collections import Counter
from functools import lru_cache

import numpy as np
from sqlalchemy import select

from .config import settings
from .db import Chunk, Document, Session

STOP = set("a an and are as at be but by can do does for from hello hi how i if in is it me my need of on or our "
           "please so thank thanks that the this to us was we what when which will with would you your also have has about".split())


def words(text: str) -> list[str]:
    found = [w for w in re.findall(r"[^\W_]+", text.lower()) if w not in STOP and len(w) > 1]
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in found]


@lru_cache
def embedder():
    if not settings.embedding_model:
        return None
    from langchain.embeddings import init_embeddings
    return init_embeddings(settings.embedding_model)


def read_file(name: str, data: bytes) -> str:
    ext = name.rsplit(".", 1)[-1].lower()
    if ext == "pdf":
        from pypdf import PdfReader
        return "\n\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
    if ext == "docx":
        import docx
        d = docx.Document(io.BytesIO(data))
        rows = [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows]
        return "\n\n".join([p.text for p in d.paragraphs] + rows)
    if ext in ("txt", "md"):
        return data.decode("utf-8", "replace")
    raise ValueError("Use a PDF, Word (.docx), .txt or .md file.")


def split(text: str, size: int = 900) -> list[str]:
    """Pack whole paragraphs into chunks. Headings stay with the text below them."""
    blocks = []
    for block in re.split(r"\n\s*\n", text.replace("\x00", "")):
        block = block.strip()
        while len(block) > size:
            cut = max(block.rfind(". ", 0, size) + 1, block.rfind("\n", 0, size))
            cut = cut if cut > size // 3 else size
            blocks.append(block[:cut].strip())
            block = block[cut:].strip()
        if block:
            blocks.append(block)
    out, current = [], ""
    for b in blocks:
        short_heading = current and len(current) < 80
        if current and not short_heading and len(current) + len(b) > size // 4:
            out.append(current)
            current = b
        else:
            current = f"{current}\n{b}" if current else b
    return out + [current] if current else out


def add_document(user_id: int, title: str, text: str) -> int:
    parts = split(text)
    if not parts:
        raise ValueError("No text found. Scanned PDFs need to be converted to text first.")
    vectors = embedder().embed_documents(parts) if embedder() else [None] * len(parts)
    with Session() as db:
        doc = Document(user_id=user_id, title=title[:300])
        db.add(doc)
        db.flush()
        db.add_all(Chunk(document_id=doc.id, user_id=user_id, text=t, embedding=v) for t, v in zip(parts, vectors))
        db.commit()
        return doc.id


def search(user_id: int, query: str, k: int = 4) -> list[dict]:
    """Hybrid search: meaning (embeddings, when configured) plus rare-word overlap."""
    with Session() as db:
        rows = db.execute(select(Chunk, Document.title).join(Document, Document.id == Chunk.document_id)
                          .where(Chunk.user_id == user_id)).all()
    q = set(words(query))
    if not rows or not q:
        return []
    bags = [Counter(words(c.text)) for c, _ in rows]
    df = Counter(w for b in bags for w in b)
    idf = {w: math.log(1 + len(rows) / df[w]) if df[w] else math.log(2 + len(rows)) for w in q}
    lexical = np.array([sum(idf[w] for w in q if w in b) for b in bags]) / (sum(idf.values()) or 1)
    score = lexical
    if embedder() and all(c.embedding for c, _ in rows):
        m, v = np.array([c.embedding for c, _ in rows]), np.array(embedder().embed_query(query))
        cosine = m @ v / (np.linalg.norm(m, axis=1) * np.linalg.norm(v) + 1e-9)
        score = 0.7 * cosine + 0.3 * lexical
    best = [i for i in np.argsort(-score)[:k] if score[i] > 0]
    return [{"id": rows[i][0].id, "title": rows[i][1], "text": rows[i][0].text, "score": round(float(score[i]), 3)} for i in best]
