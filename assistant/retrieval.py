"""Keyword (BM25) search over the policy documents.

Each document is split into sections on its "## " headings, so a search returns
a short passage instead of a whole file. A passage keeps its document id (the
file name without .md), which is what the agent cites.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from rank_bm25 import BM25Okapi

TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


@dataclass
class Passage:
    doc_id: str
    section: str
    text: str


def load_passages(docs_dir: Path) -> list[Passage]:
    passages = []
    for path in sorted(docs_dir.glob("*.md")):
        doc_id = path.stem
        section, lines = "Overview", []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                if "".join(lines).strip():
                    passages.append(Passage(doc_id, section, "\n".join(lines).strip()))
                section, lines = line[3:].strip(), []
            else:
                lines.append(line)
        if "".join(lines).strip():
            passages.append(Passage(doc_id, section, "\n".join(lines).strip()))
    return passages


class PolicyIndex:
    def __init__(self, docs_dir: Path):
        self.passages = load_passages(docs_dir)
        if not self.passages:
            raise FileNotFoundError(f"No .md documents found in {docs_dir}")
        # The section title is indexed with the text: "Electronics" in a heading should match.
        self.bm25 = BM25Okapi([tokenize(f"{p.section} {p.text}") for p in self.passages])

    def read(self, doc_id: str) -> str | None:
        """Whole document, for when search found the right file but not the right section."""
        sections = [f"## {p.section}\n{p.text}" for p in self.passages if p.doc_id == doc_id]
        return "\n\n".join(sections) or None

    def search(self, query: str, k: int = 4) -> list[dict]:
        scores = self.bm25.get_scores(tokenize(query))
        ranked = sorted(zip(scores, self.passages), key=lambda x: x[0], reverse=True)
        return [
            {"doc_id": p.doc_id, "section": p.section, "text": p.text, "score": round(float(s), 2)}
            for s, p in ranked[:k]
            if s > 0  # no shared words at all: not a match, don't hand the model noise
        ]
