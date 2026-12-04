"""Поиск по базе знаний и данным проекта: BM25 по фрагментам файлов плюс описания из index.md.

Без внешних зависимостей. Русские слова приводятся к основе отсечением типичных окончаний —
этого достаточно для небольших баз практики. Результат — файлы с лучшим фрагментом и диапазоном
строк, чтобы ответ мог сослаться на конкретное место: [src:путь#L10-L18].
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

TEXT_SUFFIXES = {".md", ".txt", ".csv", ".tsv", ".yml", ".yaml"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "runs", ".pytest_cache"}

_STOP = set(
    """и в во на по про о об от до для с со к ко у за из что как это мы я ты он она они вы ли же бы не ни а но
    или когда где кто какой какая какие каких какую каков какова чем при над под между также то так все всё его её их
    the a an of to in on for and or is are what which how""".split()
)
_ENDINGS = sorted(
    """ами ями ого его ому ему ыми ими ых их ой ей ий ый ая яя ое ее ые ие ую юю ом ем ам ям ах ях ов ев
    ия ья ие ье ию ью ии ость ости остью ение ения ению ением ении ать ять ить ешь ет ут ют ит ат ят ла ло ли
    ся сь ться а я о е ы и у ю ь s es ing ed""".split(),
    key=len,
    reverse=True,
)


def stem(word: str) -> str:
    w = word.lower().replace("ё", "е")
    if w.isdigit() or len(w) <= 4:
        return w
    for end in _ENDINGS:
        if w.endswith(end) and len(w) - len(end) >= 4:
            return w[: -len(end)]
    return w


def tokenize(text: str) -> List[str]:
    words = re.findall(r"[a-zа-яё0-9]+", text.lower().replace("ё", "е"))
    return [stem(w) for w in words if w not in _STOP and len(w) > 1]


@dataclass
class Chunk:
    path: str
    start: int  # номер первой строки (с 1)
    end: int
    title: str
    text: str
    tokens: List[str] = field(default_factory=list)


@dataclass
class Hit:
    path: str
    score: float
    start: int
    end: int
    title: str
    snippet: str

    @property
    def citation(self) -> str:
        return f"[src:{self.path}#L{self.start}-L{self.end}]"


def parse_index(index_path: Path) -> Dict[str, str]:
    """Читает описания файлов из index.md: строки таблицы | `путь` | описание |."""
    if not index_path.is_file():
        return {}
    out: Dict[str, str] = {}
    for line in index_path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*`([^`]+)`\s*\|\s*(.+?)\s*\|\s*$", line)
        if m:
            out[m.group(1).strip()] = m.group(2).strip()
    return out


def _merge_starts(starts: List[int], lines: List[str]) -> List[int]:
    """Склеивает раздел, в котором только заголовок, со следующим: голый заголовок — плохая цитата."""
    out: List[int] = []
    previous_empty = False
    for n, st in enumerate(starts):
        nxt = starts[n + 1] if n + 1 < len(starts) else len(lines)
        has_body = any(l.strip() for l in lines[st + 1 : nxt])
        if previous_empty:
            previous_empty = not has_body
            continue
        out.append(st)
        previous_empty = not has_body
    return out


def chunk_file(root: Path, path: Path, max_lines: int = 60) -> List[Chunk]:
    rel = path.relative_to(root).as_posix()
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return []
    # Frontmatter не становится отдельным фрагментом: его description добавляется ко всем фрагментам файла
    body_start, front_desc = 0, ""
    if lines[0].strip() == "---":
        for i in range(1, min(len(lines), 40)):
            if lines[i].strip() == "---":
                body_start = i + 1
                break
            if lines[i].startswith("description:"):
                front_desc = lines[i].split(":", 1)[1].strip()
    if path.suffix.lower() in (".csv", ".tsv"):
        spans = [(1, min(len(lines), max_lines), rel)]
    else:
        starts = [i for i, line in enumerate(lines) if line.startswith("#") and i >= body_start]
        if not starts or starts[0] != body_start:
            starts = [body_start] + starts
        starts = _merge_starts(starts, lines)
        spans = []
        for n, s in enumerate(starts):
            e = (starts[n + 1] if n + 1 < len(starts) else len(lines))
            title = lines[s].lstrip("# ").strip() if lines[s].startswith("#") else rel
            # Длинные разделы режем окнами, чтобы ссылка указывала на конкретное место
            for ws in range(s, e, max_lines):
                spans.append((ws + 1, min(e, ws + max_lines), title))
    chunks = []
    for start, end, title in spans:
        text = "\n".join(lines[start - 1 : end])
        if text.strip():
            chunks.append(Chunk(rel, start, end, f"{title} {front_desc}".strip(), text))
    return chunks


class Retriever:
    def __init__(self, root: Path, roots: Sequence[str], index_file: Optional[str] = "index.md",
                 use_index: bool = True, k1: float = 1.5, b: float = 0.75):
        self.root = Path(root).resolve()
        self.descriptions = parse_index(self.root / index_file) if (use_index and index_file) else {}
        self.chunks: List[Chunk] = []
        for rel in roots:
            base = self.root / rel
            files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file()) if base.is_dir() else []
            for path in files:
                if path.suffix.lower() not in TEXT_SUFFIXES or SKIP_DIRS & set(path.parts):
                    continue
                for ch in chunk_file(self.root, path):
                    extra = self.descriptions.get(ch.path, "")
                    ch.tokens = tokenize(f"{ch.title} {ch.text} {extra} {extra}")  # описание весит вдвое
                    self.chunks.append(ch)
        self.k1, self.b = k1, b
        self.df: Counter = Counter()
        for ch in self.chunks:
            self.df.update(set(ch.tokens))
        self.avgdl = (sum(len(c.tokens) for c in self.chunks) / len(self.chunks)) if self.chunks else 0.0

    def _score(self, q: List[str], ch: Chunk) -> float:
        n = len(self.chunks)
        tf = Counter(ch.tokens)
        dl = len(ch.tokens) or 1
        score = 0.0
        for term in q:
            if term not in tf:
                continue
            idf = math.log(1 + (n - self.df[term] + 0.5) / (self.df[term] + 0.5))
            freq = tf[term]
            score += idf * freq * (self.k1 + 1) / (freq + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
        return score

    def search(self, query: str, k: int = 5) -> List[Hit]:
        q = tokenize(query)
        best: Dict[str, Hit] = {}
        for ch in self.chunks:
            s = self._score(q, ch)
            if s <= 0:
                continue
            if ch.path not in best or s > best[ch.path].score:
                best[ch.path] = Hit(ch.path, s, ch.start, ch.end, ch.title, ch.text[:400])
        return sorted(best.values(), key=lambda h: -h.score)[:k]


def default_roots(root: Path) -> List[str]:
    """В рабочей системе ищем в kb/, engagements/, practice/; в шаблоне — в demo/."""
    live = [r for r in ("kb", "engagements", "practice") if (root / r).exists()]
    return live or ["demo"]


def dedupe(items: Iterable[str]) -> List[str]:
    seen, out = set(), []
    for x in items:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out
