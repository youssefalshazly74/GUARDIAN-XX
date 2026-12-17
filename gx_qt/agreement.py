"""The agreement text, split for display (owner decision Q5): `agreement_draft.CONSENT_TEXT` is parsed by its numbered headings
("1. WHAT THIS STUDY IS") into the canvas's section list; the lines before the first heading stay as a preamble; every line is
kept exactly as written (headings are not re-cased, bullets keep their indentation, bracketed gaps such as
"[ ... - not yet provided ]" become gap boxes but keep their text). Joining every block's `lines` with newlines gives back
CONSENT_TEXT character for character (test). The draft banner and DRAFT_LABEL are shown around it by the screens (AG-7).
"""
from __future__ import annotations

import re

HEADING = re.compile(r"^(\d+)\.\s+(.+)$")
GAP = re.compile(r"^\[ .* \]$")


def parse(text: str) -> list[dict]:
    """Returns blocks: {"kind": "preamble"|"section", "n": str, "title": str, "lines": [raw lines],
    "items": [{"kind": "heading"|"para"|"bullet"|"gap"|"blank", "text": str}]}."""
    blocks: list[dict] = []
    current = {"kind": "preamble", "n": "", "title": "", "lines": [], "items": []}
    for raw in text.split("\n"):
        m = HEADING.match(raw)
        if m and m.group(2).isupper():
            blocks.append(current)
            current = {"kind": "section", "n": m.group(1), "title": m.group(2), "lines": [raw],
                       "items": [{"kind": "heading", "text": raw}]}
            continue
        current["lines"].append(raw)
        stripped = raw.strip()
        if not stripped:
            kind = "blank"
        elif GAP.match(stripped):
            kind = "gap"
        elif raw.startswith("  ") and stripped.startswith("•"):
            kind = "bullet"
        else:
            kind = "para"
        current["items"].append({"kind": kind, "text": raw})
    blocks.append(current)
    return [b for b in blocks if b["lines"]]


def joined(blocks: list[dict]) -> str:
    return "\n".join(line for b in blocks for line in b["lines"])


def consent_blocks() -> list[dict]:
    from agent.src.agreement_draft import CONSENT_TEXT

    blocks = parse(CONSENT_TEXT)
    assert joined(blocks) == CONSENT_TEXT, "the agreement must be shown unchanged"
    return blocks
