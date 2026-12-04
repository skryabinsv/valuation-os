"""Проверка цифр и ссылок в ответе или черновике отчёта.

Синтаксис цитат в тексте:
- `[src:путь/к/файлу#локатор]`        — число взято из файла (см. sources.py);
- `[calc:область/метрика@период]`      — число посчитано семантическим слоем (scripts/metrics.py);
- `[assume:область/A-01]`              — допущение из реестра assumptions.csv.

Единица проверки — абзац, пункт списка или строка таблицы. Каждая фактическая цифра в единице должна
совпасть хотя бы с одним источником, процитированным в той же единице. У строк таблицы источники
можно дать в подписи сразу над таблицей или под ней («Источник: [src:…]»).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .numbers import Number, extract_numbers, matches_absolute, matches_flexible, scale_word_in
from .semantic import SemanticError, SemanticLayer
from .sources import SourceError, resolve, split_ref

CITATION_RE = re.compile(r"\[(?P<kind>src|calc|assume)\s*:\s*(?P<ref>[^\]\n]+?)\s*\]")
_CODE_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}")


@dataclass
class Citation:
    kind: str
    ref: str
    status: str = "ok"  # ok | missing_file | bad_locator | unknown_metric | missing_data | error
    detail: str = ""
    has_locator: bool = True
    in_retrieved: Optional[bool] = None
    value: Optional[float] = None  # для calc/assume — посчитанное значение
    unit_kind: str = ""
    numbers: List[Number] = field(default_factory=list)  # для src — числа фрагмента
    files: List[str] = field(default_factory=list)  # физические файлы-источники

    @property
    def label(self) -> str:
        return f"[{self.kind}:{self.ref}]"


@dataclass
class CheckedNumber:
    raw: str
    value: float
    kind: str
    unit_text: str
    status: str  # supported | uncited | mismatch
    citation: Optional[str] = None
    detail: str = ""


@dataclass
class Report:
    numbers: List[CheckedNumber] = field(default_factory=list)
    citations: List[Citation] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def unsupported(self) -> List[CheckedNumber]:
        return [n for n in self.numbers if n.status != "supported"]

    @property
    def ok(self) -> bool:
        return not self.unsupported and all(c.status == "ok" for c in self.citations)

    def summary(self) -> Dict[str, float]:
        total = len(self.numbers)
        cits = len(self.citations)
        valid = sum(1 for c in self.citations if c.status == "ok")
        src = [c for c in self.citations if c.kind == "src"]
        in_ret = [c for c in src if c.in_retrieved is not None]
        return {
            "numbers_total": total,
            "numbers_supported": sum(1 for n in self.numbers if n.status == "supported"),
            "numbers_uncited": sum(1 for n in self.numbers if n.status == "uncited"),
            "numbers_mismatch": sum(1 for n in self.numbers if n.status == "mismatch"),
            "citations_total": cits,
            "citations_valid": valid,
            "citations_without_locator": sum(1 for c in src if not c.has_locator),
            "citations_outside_retrieval": sum(1 for c in in_ret if not c.in_retrieved),
        }

    def cited_files(self) -> List[str]:
        out: List[str] = []
        for c in self.citations:
            for f in c.files:
                if f not in out:
                    out.append(f)
        return out


@dataclass
class _Unit:
    text: str
    citations: List[Citation]
    context_scale: Optional[float] = None


def _strip_noise(text: str) -> str:
    """Убирает код и HTML-комментарии, сохраняя переносы строк."""
    def blank(m):
        return re.sub(r"[^\n]", " ", m.group(0))
    text = _CODE_FENCE_RE.sub(blank, text)
    text = _HTML_COMMENT_RE.sub(blank, text)
    return _INLINE_CODE_RE.sub(blank, text)


def _split_units(text: str) -> List[tuple]:
    """Делит markdown на единицы: (тип, текст, индекс таблицы)."""
    units: List[tuple] = []
    lines = text.splitlines()
    para: List[str] = []
    table_id = 0
    in_table = False

    def flush():
        if para:
            units.append(("para", "\n".join(para), None))
            para.clear()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|"):
            flush()
            if not in_table:
                table_id += 1
                in_table = True
            kind = "table_sep" if _TABLE_SEP_RE.match(stripped) else "table_row"
            units.append((kind, line, table_id))
            continue
        in_table = False
        if not stripped:
            flush()
        elif re.match(r"^\s*([-*+]|\d+[.)])\s+", line) or stripped.startswith("#"):
            flush()
            units.append(("item", line, None))
        else:
            para.append(line)
    flush()
    return units


class CitationChecker:
    def __init__(self, root: Path, layer: Optional[SemanticLayer] = None, rel_tol: float = 1e-3):
        self.root = Path(root).resolve()
        self.layer = layer or SemanticLayer(self.root)
        self.rel_tol = rel_tol
        self._cache: Dict[str, Citation] = {}

    # ---------- цитаты ----------
    def resolve_citation(self, kind: str, ref: str) -> Citation:
        key = f"{kind}:{ref}"
        if key in self._cache:
            return self._cache[key]
        cit = Citation(kind=kind, ref=ref)
        try:
            if kind == "src":
                path, locator = split_ref(ref)
                cit.has_locator = bool(locator)
                snippet = resolve(self.root, ref)
                cit.numbers = snippet.numbers
                cit.files = [path]
            elif kind == "calc":
                result = self.layer.query_ref(ref)
                cit.value = result.value
                cit.unit_kind = result.unit.kind
                cit.files = self.layer.source_files(result)
                cit.detail = f"{result.label}: {result.formula}"
            elif kind == "assume":
                scope, _, aid = ref.partition("/")
                row = self.layer.assumption(scope, aid)
                cit.value = float(row["value"].replace(",", "."))
                cit.unit_kind = "percent" if row.get("unit", "").strip() == "%" else "number"
                scope_obj = self.layer.scope(scope)
                cit.files = [scope_obj.data_path("assumptions").relative_to(self.root).as_posix()]
                if not row.get("approved_by"):
                    cit.detail = "допущение не утверждено"
        except SourceError as exc:
            cit.status = "missing_file" if "не найден" in str(exc) else "bad_locator"
            cit.detail = str(exc)
        except SemanticError as exc:
            name = type(exc).__name__
            cit.status = "missing_data" if name == "MissingData" else "unknown_metric"
            cit.detail = str(exc)
        except Exception as exc:  # noqa: BLE001 - любая ошибка источника должна стать видимой
            cit.status = "error"
            cit.detail = f"{type(exc).__name__}: {exc}"
        self._cache[key] = cit
        return cit

    # ---------- проверка ----------
    def check(self, markdown: str, retrieved: Optional[Sequence[str]] = None,
              reporting_scale: Optional[float] = None) -> Report:
        report = Report()
        clean = _strip_noise(markdown)
        raw_units = _split_units(clean)
        retrieved_set = {r.split("#", 1)[0].strip() for r in retrieved} if retrieved is not None else None

        # Подписи таблиц: абзац непосредственно до или после таблицы, если в нём есть цитата
        table_caption: Dict[int, List[Citation]] = {}
        table_scale: Dict[int, Optional[float]] = {}
        for i, (kind, text, tid) in enumerate(raw_units):
            if kind == "table_row" and tid not in table_scale:
                table_scale[tid] = scale_word_in(text)  # первая строка — заголовок
            if kind in ("table_row", "table_sep") and tid not in table_caption:
                caps: List[Citation] = []
                for j in (i - 1,):
                    if 0 <= j < len(raw_units) and raw_units[j][0] in ("para", "item"):
                        caps += self._citations_in(raw_units[j][1], report, retrieved_set, register=False)
                k = i
                while k < len(raw_units) and raw_units[k][2] == tid:
                    k += 1
                if k < len(raw_units) and raw_units[k][0] in ("para", "item"):
                    caps += self._citations_in(raw_units[k][1], report, retrieved_set, register=False)
                table_caption[tid] = caps

        for kind, text, tid in raw_units:
            if kind == "table_sep":
                continue
            cits = self._citations_in(text, report, retrieved_set, register=True)
            context_scale = None
            if kind == "table_row":
                context_scale = table_scale.get(tid)
                if not cits:
                    cits = table_caption.get(tid, [])
            body = CITATION_RE.sub(lambda m: " " * len(m.group(0)), text)
            for num in extract_numbers(body):
                report.numbers.append(self._check_number(num, body, cits, context_scale, reporting_scale))

        for cit in report.citations:
            if cit.kind == "src" and not cit.has_locator and cit.status == "ok":
                report.warnings.append(f"{cit.label}: ссылка без локатора, проверка шла по всему файлу")
            if cit.detail == "допущение не утверждено":
                report.warnings.append(f"{cit.label}: допущение не утверждено менеджером проекта")
        return report

    def _citations_in(self, text: str, report: Report, retrieved_set, register: bool) -> List[Citation]:
        cits = []
        for m in CITATION_RE.finditer(text):
            cit = replace(self.resolve_citation(m.group("kind"), m.group("ref")))  # копия: отчёты не делят состояние
            if retrieved_set is not None and cit.kind == "src":
                cit.in_retrieved = split_ref(cit.ref)[0] in retrieved_set
            cits.append(cit)
            if register and all(c.label != cit.label for c in report.citations):
                report.citations.append(cit)
        return cits

    def _check_number(self, num: Number, body: str, cits: List[Citation], context_scale, reporting_scale) -> CheckedNumber:
        unit_text = body[num.end : num.end + 12].strip().split("\n")[0]
        checked = CheckedNumber(raw=num.raw, value=num.value, kind=num.kind, unit_text=unit_text, status="uncited")
        usable = [c for c in cits if c.status == "ok"]
        if not cits:
            checked.detail = "у цифры нет источника в том же абзаце, пункте или строке таблицы"
            return checked
        if not usable:
            checked.status = "mismatch"
            checked.citation = cits[0].label
            checked.detail = f"источник не разрешился: {cits[0].detail}"
            return checked
        for cit in usable:
            if cit.kind == "src":
                hit = matches_flexible(num, cit.numbers, self.rel_tol)
                if hit is not None:
                    checked.status, checked.citation = "supported", cit.label
                    return checked
            else:
                target = cit.value if cit.value is not None else float("nan")
                scale = self._reporting_scale_for(cit) or reporting_scale
                if matches_absolute(num, target, context_scale, scale, self.rel_tol):
                    checked.status, checked.citation = "supported", cit.label
                    return checked
        checked.status = "mismatch"
        checked.citation = ", ".join(c.label for c in usable)
        checked.detail = "цифра не совпадает ни с одним источником абзаца (проверьте значение, масштаб, период)"
        return checked

    def _reporting_scale_for(self, cit: Citation) -> Optional[float]:
        if cit.kind != "calc" or cit.unit_kind != "money":
            return None
        scope = cit.ref.split("/", 1)[0]
        try:
            return self.layer.scope(scope).reporting_scale
        except SemanticError:
            return None


def check_text(markdown: str, root: Path, retrieved: Optional[Sequence[str]] = None) -> Report:
    return CitationChecker(root).check(markdown, retrieved=retrieved)
