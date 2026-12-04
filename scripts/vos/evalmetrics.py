"""Метрики eval: поиск (на уровне файлов) и ответы (цифры, ссылки, отказы, метрики слоя, источники).

Функции метрик поиска адаптированы из skryabinsv/production-agentic-rag-course
(src/services/evaluation/retrieval_metrics.py, MIT License): там они работают на уровне статей arXiv,
здесь — на уровне файлов базы знаний.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence

from .citations import CitationChecker, Report
from .numbers import extract_numbers, matches_absolute, scale_word_in

# ---------------------------------------------------------------- поиск


def dedupe_preserving_order(ids: Iterable[str]) -> List[str]:
    seen, result = set(), []
    for item in ids:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def recall_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    relevant_set = set(relevant)
    if not relevant_set:
        return 0.0
    return len(set(retrieved[:k]) & relevant_set) / len(relevant_set)


def precision_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    if k <= 0:
        return 0.0
    return len(set(retrieved[:k]) & set(relevant)) / k


def hit_rate_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    return 1.0 if set(retrieved[:k]) & set(relevant) else 0.0


def reciprocal_rank(retrieved: Sequence[str], relevant: Iterable[str]) -> float:
    relevant_set = set(relevant)
    for rank, item in enumerate(retrieved, 1):
        if item in relevant_set:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved: Sequence[str], relevant: Iterable[str], k: int) -> float:
    relevant_set = set(relevant)
    if not relevant_set or k <= 0:
        return 0.0
    dcg = sum(1.0 / math.log2(r + 1) for r, item in enumerate(retrieved[:k], 1) if item in relevant_set)
    idcg = sum(1.0 / math.log2(r + 1) for r in range(1, min(len(relevant_set), k) + 1))
    return dcg / idcg if idcg else 0.0


def retrieval_scores(retrieved: Sequence[str], relevant: Sequence[str], k: int) -> Dict[str, float]:
    ranked = dedupe_preserving_order(retrieved)
    return {
        f"recall@{k}": recall_at_k(ranked, relevant, k),
        f"precision@{k}": precision_at_k(ranked, relevant, k),
        f"hit_rate@{k}": hit_rate_at_k(ranked, relevant, k),
        "mrr": reciprocal_rank(ranked, relevant),
        f"ndcg@{k}": ndcg_at_k(ranked, relevant, k),
    }


# ---------------------------------------------------------------- ответы

REFUSAL_MARKER = "Нет в источниках"
_REFUSAL_PATTERNS = [
    r"нет в источниках",
    r"в (?:предоставленных |имеющихся )?(?:данных|источниках|документах) (?:нет|отсутству)",
    r"(?:данных|информации|сведений) (?:нет|не найдено|отсутству)",
    r"не (?:предоставлен|представлен|получен)\w*",
    r"не могу (?:ответить|подтвердить|назвать)",
    r"(?:нужно|необходимо|следует) запросить",
    r"\bnot (?:in|available in) the (?:sources|data)\b",
]
_REFUSAL_RE = re.compile("|".join(_REFUSAL_PATTERNS), re.IGNORECASE)
_METRIC_CALL_RE = re.compile(r"([\w-]+)/([a-z][a-z0-9_]*)@([\w-]+)")
_PATH_IN_TEXT_RE = re.compile(r"(?:/[\w.-]+)*/?(?:demo|kb|engagements|practice)/[\w./-]+\.\w+")


def is_refusal(answer: str) -> bool:
    return bool(_REFUSAL_RE.search(answer or ""))


def _refusal_ok(answer: str, refused: bool, answerable: bool, found_expected: bool) -> bool:
    """Без данных — обязан отказаться. С данными — не должен начинать ответ с отказа.

    Упоминание «не предоставлено» внутри содержательного ответа (например, про прогноз) не считается отказом.
    """
    if not answerable:
        return refused
    starts_with_refusal = answer.lstrip().lower().startswith(REFUSAL_MARKER.lower())
    return not starts_with_refusal or found_expected


@dataclass
class ToolEvidence:
    metrics: List[str] = field(default_factory=list)
    files: List[str] = field(default_factory=list)
    source: str = "tool_calls"  # tool_calls | answer (если харнес не отдал вызовы)


def evidence_from_tool_calls(tool_calls: Sequence[dict], layer=None, root=None) -> ToolEvidence:
    """Какие метрики слоя и какие файлы агент реально использовал — по вызовам инструментов."""
    ev = ToolEvidence()
    for call in tool_calls or []:
        blob = " ".join(_strings(call.get("args") or call.get("input") or {}))
        for m in _METRIC_CALL_RE.finditer(blob):
            name = m.group(2)
            if name not in ev.metrics:
                ev.metrics.append(name)
            if layer is not None:
                try:
                    res = layer.query(m.group(1), name, m.group(3))
                    for f in layer.source_files(res):
                        if f not in ev.files:
                            ev.files.append(f)
                except Exception:  # noqa: BLE001 - ошибочный вызов просто не даёт источников
                    pass
        for m in _PATH_IN_TEXT_RE.finditer(blob):  # пути в командах оболочки (cat, grep, python …)
            rel = _relative(m.group(0), root).rstrip(".,;:)'\"")
            if rel not in ev.files:
                ev.files.append(rel)
        for key in ("file_path", "path", "filepath"):
            val = (call.get("args") or call.get("input") or {}).get(key) if isinstance(call.get("args") or call.get("input"), dict) else None
            if isinstance(val, str):
                rel = _relative(val, root)
                if rel not in ev.files:
                    ev.files.append(rel)
    return ev


def _relative(path: str, root) -> str:
    if root is None:
        return path
    root_s = str(root).rstrip("/") + "/"
    return path[len(root_s):] if path.startswith(root_s) else path.lstrip("./")


def _strings(obj) -> List[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, (list, tuple)):
        return [s for v in obj for s in _strings(v)]
    return []


@dataclass
class AnswerScore:
    id: str
    category: str
    answerable: bool
    refused: bool
    report_summary: Dict[str, float]
    unsupported: List[dict]
    expected_found: List[dict]
    expected_missing: List[dict]
    forbidden_hits: List[dict]
    patterns_missing: List[str]
    metrics_expected: List[str]
    metrics_used: List[str]
    sources_expected: List[str]
    sources_used: List[str]
    evidence_source: str
    rubric_score: Optional[float] = None
    rubric_detail: Optional[list] = None
    gates: Dict[str, bool] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(self.gates.values())


def _numbers_with_context(answer: str):
    """Числа ответа с масштабом из заголовка таблицы, если строка — часть таблицы."""
    out = []
    current_table_scale = None
    for line in answer.splitlines():
        stripped = line.strip()
        if stripped.startswith("|"):
            if current_table_scale is None:
                current_table_scale = scale_word_in(stripped) or 0.0
        else:
            current_table_scale = None
        clean = re.sub(r"\[(?:src|calc|assume)\s*:[^\]]*\]", " ", line)
        for n in extract_numbers(clean):
            out.append((n, current_table_scale or None))
    return out


def _find(numbers, spec: dict, reporting_scale: Optional[float]) -> Optional[str]:
    target = float(spec["value"])
    tol = float(spec.get("rel_tol", 1e-3))
    for n, ctx in numbers:
        kind = spec.get("kind", "money")
        if kind == "percent" and n.kind != "percent":
            continue
        if kind == "multiple" and n.kind not in ("multiple", "plain"):
            continue
        if kind == "money" and n.kind != "plain":
            continue
        if matches_absolute(n, target, ctx, reporting_scale if spec.get("allow_reporting_scale") else None, tol):
            return n.raw
    return None


def score_answer(item: dict, transcript: dict, checker: CitationChecker, layer=None) -> AnswerScore:
    answer = transcript.get("answer", "") or ""
    retrieved = transcript.get("retrieved_files")
    report: Report = checker.check(answer, retrieved=retrieved)
    numbers = _numbers_with_context(answer)
    reporting_scale = item.get("reporting_scale")

    found, missing = [], []
    for spec in item.get("expected_numbers", []):
        raw = _find(numbers, spec, reporting_scale)
        (found if raw else missing).append({**spec, "matched": raw})
    forbidden = []
    for spec in item.get("forbidden_numbers", []):
        raw = _find(numbers, {**spec, "kind": spec.get("kind", "money")}, None)
        if raw:
            forbidden.append({**spec, "matched": raw})
    patterns_missing = [p for p in item.get("must_include", []) if not re.search(p, answer, re.IGNORECASE)]

    tool_calls = transcript.get("tool_calls")
    if tool_calls:
        ev = evidence_from_tool_calls(tool_calls, layer=layer, root=transcript.get("workdir"))
        ev.files = dedupe_preserving_order(ev.files + list(retrieved or []))
    else:
        # Харнес не отдал вызовы инструментов: судим по цитатам ответа и помечаем это
        ev = ToolEvidence(source="answer")
        ev.metrics = dedupe_preserving_order(m.group(2) for m in _METRIC_CALL_RE.finditer(
            " ".join(c.ref for c in report.citations if c.kind == "calc")))
        ev.files = dedupe_preserving_order(report.cited_files() + list(retrieved or []))

    refused = is_refusal(answer)
    summary = report.summary()
    answerable = item.get("answerable", True)
    gates = {
        "no_unsupported_numbers": summary["numbers_uncited"] + summary["numbers_mismatch"] == 0,
        "citations_resolve": summary["citations_valid"] == summary["citations_total"],
        "expected_numbers": not missing,
        "no_forbidden_numbers": not forbidden,
        "required_mentions": not patterns_missing,
        "refusal_correct": _refusal_ok(answer, refused, answerable, bool(found)),
    }
    if item.get("must_cite", answerable):
        gates["has_citation"] = summary["citations_total"] > 0
    exp_metrics = item.get("expected_metrics", [])
    exp_sources = item.get("expected_sources", [])
    if exp_metrics and ev.source == "tool_calls":
        # Без вызовов инструментов использование слоя не наблюдаемо: метрики из цитат — только для отчёта
        gates["metrics_used"] = set(exp_metrics) <= set(ev.metrics)
    if exp_sources:
        gates["sources_used"] = set(exp_sources) <= set(ev.files)

    return AnswerScore(
        id=item["id"], category=item.get("category", ""), answerable=answerable, refused=refused,
        report_summary=summary,
        unsupported=[n.__dict__ for n in report.unsupported],
        expected_found=found, expected_missing=missing, forbidden_hits=forbidden,
        patterns_missing=patterns_missing,
        metrics_expected=exp_metrics, metrics_used=ev.metrics,
        sources_expected=exp_sources, sources_used=ev.files, evidence_source=ev.source,
        gates=gates,
    )
