#!/usr/bin/env python3
"""Split a study source (Markdown / plain text) into chapters. Stdlib only, no LLM.

Heading priority: Markdown headings (# / ## / ###) -> Chinese "第X章/节/讲/课/篇/回"
-> English "Chapter/Part/Lecture/Unit N" -> numbered lines ("一、" / "1.") -> whole text as 1 chapter.
Text before the first heading becomes "前言" only if it has real prose (a title line or a
"> source note" blockquote is dropped). Over-long chapters are cut at paragraph / sentence ends into "标题（续 n）".

Usage:
  python3 split_chapters.py SOURCE.md [--max-chars 6000] [--min-chars 40]
Prints JSON: {"chapters": [{"id": "ch1", "title": "...", "start": 0, "end": 123, "chars": 123}]}
start/end are character offsets into the source file (UTF-8 decoded), so text = source[start:end].
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MD_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
CN_CHAPTER = re.compile(r"^\s*(第[0-9一二三四五六七八九十百零〇两]+[章节讲课篇回部单元]+)[\s:：、.]*(.{0,40})$")
EN_CHAPTER = re.compile(r"^\s*(?:chapter|part|lecture|unit)\s+(?:\d{1,3}|[ivxlcdm]{1,8})\b.{0,60}$", re.I)
NUMBERED = re.compile(r"^\s*(?:[一二三四五六七八九十]+、|\d{1,2}[.、](?!\d))\s*\S.{0,40}$")
SENT_END = re.compile(r"[。！？；!?;…]+[”’\"'』」)）】》]*|\n\s*\n")


def _lines_with_offsets(text: str):
    pos = 0
    for line in text.splitlines(keepends=True):
        yield pos, line
        pos += len(line)


def _md_level(lines) -> int | None:
    """Pick the shallowest Markdown heading level that appears at least twice (skip a lone H1 title)."""
    counts: dict[int, int] = {}
    in_code = False
    for _, line in lines:
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        m = MD_HEADING.match(line.rstrip("\n")) if not in_code else None
        if m:
            counts[len(m.group(1))] = counts.get(len(m.group(1)), 0) + 1
    for level in sorted(counts):
        if counts[level] >= 2:
            return level
    return min(counts) if counts else None


def find_headings(text: str) -> list[tuple[int, int, str]]:
    """Return [(heading_start, body_start, title)]."""
    lines = list(_lines_with_offsets(text))
    level = _md_level(lines)
    matchers = []
    if level is not None:
        matchers.append(lambda s: (m.group(2) if (m := MD_HEADING.match(s)) and len(m.group(1)) == level else None))
    matchers += [
        lambda s: ((m.group(1) + (" " + m.group(2).strip() if m.group(2).strip() else "")) if (m := CN_CHAPTER.match(s)) else None),
        lambda s: (s.strip() if EN_CHAPTER.match(s) else None),
        lambda s: (s.strip() if NUMBERED.match(s) else None),
    ]
    for match in matchers:
        found, in_code = [], False
        for pos, line in lines:
            raw = line.rstrip("\n")
            if raw.strip().startswith("```"):
                in_code = not in_code
                continue
            title = None if in_code else match(raw)
            if title:
                found.append((pos, pos + len(line), title.strip()))
        if len(found) >= 2 or (found and level is not None and match is matchers[0]):
            return found
    return []


def _cut_long(text: str, start: int, end: int, max_chars: int) -> list[tuple[int, int]]:
    pieces, cur = [], start
    while end - cur > max_chars:
        window = text[cur:cur + max_chars]
        cut = None
        for m in SENT_END.finditer(window):
            if m.end() > max_chars * 0.5:
                cut = m.end()
        cut = cur + (cut or max_chars)
        pieces.append((cur, cut))
        cur = cut
    pieces.append((cur, end))
    return pieces


def _prose_chars(segment: str) -> int:
    """Characters of real prose: ignores headings, blockquotes (source notes) and blank lines."""
    return sum(len(l.strip()) for l in segment.splitlines() if l.strip() and not l.lstrip().startswith(("#", ">")))


def split(text: str, max_chars: int = 6000, min_chars: int = 40) -> list[dict]:
    heads = find_headings(text)
    raw: list[tuple[str, int, int]] = []
    if not heads:
        raw.append(("全文", 0, len(text)))
    else:
        if _prose_chars(text[: heads[0][0]]) >= min_chars:
            raw.append(("前言", 0, heads[0][0]))
        for i, (_, body_start, title) in enumerate(heads):
            body_end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
            raw.append((title, body_start, body_end))
    chapters = []
    for title, s, e in raw:
        if not text[s:e].strip():
            continue
        parts = _cut_long(text, s, e, max_chars)
        for n, (ps, pe) in enumerate(parts):
            t = title if n == 0 else f"{title}（续 {n}）"
            chapters.append({"id": f"ch{len(chapters) + 1}", "title": t, "start": ps, "end": pe, "chars": len(text[ps:pe].strip())})
    return chapters


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("--max-chars", type=int, default=6000, help="cut chapters longer than this (default 6000)")
    ap.add_argument("--min-chars", type=int, default=40, help="keep a preface only if it has this much prose (headings and > quotes don't count)")
    args = ap.parse_args(argv)
    path = Path(args.source)
    if not path.is_file():
        print(f"error: source file not found: {path}", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        print("error: source file is empty", file=sys.stderr)
        return 2
    print(json.dumps({"source": str(path), "chapters": split(text, args.max_chars, args.min_chars)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
