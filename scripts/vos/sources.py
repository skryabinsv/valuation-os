"""Разрешение ссылок на источники: файл + место в файле → текст фрагмента.

Форматы локаторов (часть после #):
- CSV/TSV:   `revenue:2025`  — строка по значению первого столбца и столбец по заголовку;
             `L5` или `L5-L7` — строки файла.
- MD/TXT/YAML/JSON: `L12` или `L12-L15`.
- XLSX:      `Лист!C14` или `Лист!C14:D20` (значения, без формул; нужен openpyxl).
- PDF:       `p12` или `p12-p13` (текст страниц; нужен pypdf).
Без локатора берётся весь файл — это допустимо, но проверка помечает ссылку предупреждением.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from .numbers import Number, numbers_in

_LINES_RE = re.compile(r"^L(\d+)(?:-L?(\d+))?$")
_PAGES_RE = re.compile(r"^p(\d+)(?:-p?(\d+))?$", re.IGNORECASE)
_CELL_RE = re.compile(r"^(?P<sheet>.+)!(?P<range>[A-Z]+\d+(?::[A-Z]+\d+)?)$")

TEXT_SUFFIXES = {".md", ".txt", ".yml", ".yaml", ".json", ".jsonl", ".html", ".xml"}
TABLE_SUFFIXES = {".csv", ".tsv"}


class SourceError(Exception):
    """Ссылку нельзя разрешить: нет файла, неверный локатор, путь вне корня."""


@dataclass
class Snippet:
    path: str
    locator: str
    text: str
    numbers: List[Number] = field(default_factory=list)


def split_ref(ref: str) -> tuple[str, str]:
    path, _, locator = ref.strip().partition("#")
    return path.strip(), locator.strip()


def resolve(root: Path, ref: str) -> Snippet:
    path_str, locator = split_ref(ref)
    if not path_str:
        raise SourceError("пустой путь")
    root = root.resolve()
    path = (root / path_str).resolve()
    if root != path and root not in path.parents:
        raise SourceError(f"путь вне корня проекта: {path_str}")
    if not path.is_file():
        raise SourceError(f"файл не найден: {path_str}")

    suffix = path.suffix.lower()
    if suffix in TABLE_SUFFIXES:
        text = _read_table(path, locator)
    elif suffix in (".xlsx", ".xlsm"):
        text = _read_xlsx(path, locator)
    elif suffix == ".pdf":
        text = _read_pdf(path, locator)
    else:
        text = _read_lines(path.read_text(encoding="utf-8", errors="replace"), locator)
    return Snippet(path=path_str, locator=locator, text=text, numbers=numbers_in(text))


def _read_lines(content: str, locator: str) -> str:
    if not locator:
        return content
    m = _LINES_RE.match(locator)
    if not m:
        raise SourceError(f"локатор для текстового файла должен быть вида L12 или L12-L15, получено: {locator}")
    lines = content.splitlines()
    start = int(m.group(1))
    end = int(m.group(2) or start)
    if start < 1 or end < start or end > len(lines):
        raise SourceError(f"строки {locator} вне файла ({len(lines)} строк)")
    return "\n".join(lines[start - 1 : end])


def _read_table(path: Path, locator: str) -> str:
    content = path.read_text(encoding="utf-8-sig", errors="replace")
    if not locator or _LINES_RE.match(locator):
        return _read_lines(content, locator)
    if ":" not in locator:
        raise SourceError(f"локатор для таблицы должен быть вида <ключ строки>:<столбец>, получено: {locator}")
    key, column = locator.rsplit(":", 1)
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    reader = csv.reader(io.StringIO(content), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        raise SourceError("пустая таблица")
    header = [h.strip() for h in rows[0]]
    if column not in header:
        raise SourceError(f"нет столбца «{column}»; есть: {', '.join(header)}")
    col = header.index(column)
    matches = [r for r in rows[1:] if r and r[0].strip() == key.strip()]
    if not matches:
        raise SourceError(f"нет строки с ключом «{key}» в первом столбце")
    if len(matches) > 1:
        raise SourceError(f"ключ «{key}» встречается {len(matches)} раз — локатор неоднозначен")
    row = matches[0]
    return row[col] if col < len(row) else ""


def _read_xlsx(path: Path, locator: str) -> str:
    try:
        import openpyxl  # type: ignore
    except ImportError as exc:  # pragma: no cover - зависит от окружения
        raise SourceError("для .xlsx нужен пакет openpyxl (pip install openpyxl)") from exc
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    if not locator:
        parts = []
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                parts.append(" | ".join("" if v is None else str(v) for v in row))
        return "\n".join(parts)
    m = _CELL_RE.match(locator)
    if not m:
        raise SourceError(f"локатор для Excel должен быть вида Лист!C14, получено: {locator}")
    sheet = m.group("sheet").strip("'")
    if sheet not in wb.sheetnames:
        raise SourceError(f"нет листа «{sheet}»; есть: {', '.join(wb.sheetnames)}")
    ws = wb[sheet]
    cells = ws[m.group("range")]
    if not isinstance(cells, tuple):
        return "" if cells.value is None else str(cells.value)
    values = []
    for row in cells if isinstance(cells[0], tuple) else (cells,):
        values.append(" | ".join("" if c.value is None else str(c.value) for c in row))
    return "\n".join(values)


def _read_pdf(path: Path, locator: str) -> str:
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise SourceError("для .pdf нужен пакет pypdf (pip install pypdf)") from exc
    reader = PdfReader(str(path))
    total = len(reader.pages)
    if not locator:
        pages = range(total)
    else:
        m = _PAGES_RE.match(locator)
        if not m:
            raise SourceError(f"локатор для PDF должен быть вида p12 или p12-p13, получено: {locator}")
        start, end = int(m.group(1)), int(m.group(2) or m.group(1))
        if start < 1 or end > total or end < start:
            raise SourceError(f"страницы {locator} вне документа ({total} стр.)")
        pages = range(start - 1, end)
    return "\n".join(reader.pages[i].extract_text() or "" for i in pages)


def read_for_judge(root: Path, ref: str, limit: int = 4000) -> Optional[str]:
    """Фрагмент источника для LLM-судьи или рецензента: локатор плюс немного контекста."""
    try:
        snippet = resolve(root, ref)
    except SourceError:
        return None
    return snippet.text[:limit]
