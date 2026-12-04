"""Минимальный исполнитель семантического слоя.

Формат близок к dbt MetricFlow: `semantic_models` с `measures` и `dimensions`, `metrics` с типами
`simple`, `derived`, `ratio`. Агент запрашивает метрику (`alfa/ebitda@2025`), а слой сам находит
факты, применяет фильтры и формулы и возвращает значение вместе с происхождением каждого входа.

Данные описываются «областями» (scope): папка с `scope.yml`, где указано, какие файлы слоя
применяются и где лежат данные (реестр фактов проекта, таблицы практики).

Виды семантических моделей:
- `fact_registry` — реестр фактов `facts.csv` (id, metric, period, value, currency, scale, basis, source, locator);
- `table` — обычная CSV-таблица; мера = агрегат столбца (sum, mean, median, count, min, max).
"""

from __future__ import annotations

import ast
import csv
import operator
import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

QUERY_RE = re.compile(r"^(?P<scope>[\w-]+)/(?P<metric>[a-z][a-z0-9_]*)@(?P<period>[\w-]+)(?:\?basis=(?P<basis>[\w-]+))?$")
DEFAULT_ROOTS = ("engagements", "practice", "demo")


class SemanticError(Exception):
    """Ошибка описания слоя или запроса."""


class MissingData(SemanticError):
    """В источниках нет нужного факта. Помощник обязан сообщить об этом, а не подставлять оценку."""


class ConflictingData(SemanticError):
    """Для одной меры, периода и базы найдено несколько фактов."""


@dataclass
class Unit:
    kind: str = "money"  # money | x | percent | hours | count | number
    currency: Optional[str] = None
    label: str = ""


@dataclass
class Input:
    name: str
    value: float
    source: str  # путь#локатор
    fact_id: Optional[str] = None
    note: str = ""


@dataclass
class Result:
    scope: str
    metric: str
    period: str
    basis: str
    value: float  # абсолютное значение (EUR, а не тыс. EUR) или безразмерное
    unit: Unit
    display_value: float
    display_unit: str
    formula: str
    inputs: List[Input] = field(default_factory=list)
    label: str = ""

    @property
    def citation(self) -> str:
        basis = "" if self.basis in ("", "audited") else f"?basis={self.basis}"
        return f"[calc:{self.scope}/{self.metric}@{self.period}{basis}]"

    def as_dict(self) -> dict:
        return {
            "scope": self.scope,
            "metric": self.metric,
            "label": self.label,
            "period": self.period,
            "basis": self.basis,
            "value": self.value,
            "display_value": self.display_value,
            "display_unit": self.display_unit,
            "formula": self.formula,
            "citation": self.citation,
            "inputs": [i.__dict__ for i in self.inputs],
        }


def _load_yaml(path: Path) -> dict:
    if yaml is None:
        raise SemanticError("нужен PyYAML: pip install pyyaml")
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _read_csv(path: Path) -> List[Dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [{k.strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(fh)]


def _num(text: str, where: str) -> float:
    try:
        return float(text.replace(" ", "").replace(",", "."))
    except ValueError as exc:
        raise SemanticError(f"не число «{text}» в {where}") from exc


_FILTER_RE = re.compile(r"^\s*(\w+)\s*(==|!=)\s*'([^']*)'\s*$")


def _row_passes(row: Dict[str, str], expr: Optional[str]) -> bool:
    if not expr:
        return True
    for part in re.split(r"\s+and\s+", expr):
        m = _FILTER_RE.match(part)
        if not m:
            raise SemanticError(f"фильтр не распознан: «{part}». Поддерживается: col == 'значение' and col != 'значение'")
        col, op, val = m.groups()
        cell = row.get(col, "")
        if (op == "==" and cell != val) or (op == "!=" and cell == val):
            return False
    return True


_BIN_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_FUNCS = {"abs": abs, "min": min, "max": max}


def safe_eval(expr: str, values: Dict[str, float]) -> float:
    """Вычисляет формулу метрики: только числа, имена метрик, + - * /, скобки, abs/min/max."""

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise SemanticError(f"в формуле неизвестное имя «{node.id}»")
            return values[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            right = ev(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise SemanticError("деление на ноль в формуле")
            return _BIN_OPS[type(node.op)](ev(node.left), right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            val = ev(node.operand)
            return -val if isinstance(node.op, ast.USub) else val
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            return float(_FUNCS[node.func.id](*[ev(a) for a in node.args]))
        raise SemanticError(f"недопустимая конструкция в формуле: {ast.dump(node)[:80]}")

    return ev(ast.parse(expr, mode="eval"))


@dataclass
class Scope:
    name: str
    path: Path
    config: dict
    models: Dict[str, dict]
    measures: Dict[str, tuple]  # measure -> (model, measure_def)
    metrics: Dict[str, dict]

    @property
    def reporting_scale(self) -> float:
        return float(self.config.get("reporting", {}).get("scale", 1))

    @property
    def unit_label(self) -> str:
        return self.config.get("reporting", {}).get("unit_label", "")

    def data_path(self, logical: str) -> Path:
        data = self.config.get("data", {})
        if logical not in data:
            raise SemanticError(f"в {self.path / 'scope.yml'} нет пути для данных «{logical}» (раздел data)")
        return self.path / data[logical]


def roots_for(files: List[str]) -> List[str]:
    """Корни для слоя: сначала папки, на которые ссылается набор вопросов, затем стандартные."""
    first = []
    for f in files:
        top = f.split("/", 1)[0]
        if "/" in f and top not in first:
            first.append(top)
    return first + [r for r in DEFAULT_ROOTS if r not in first]


class SemanticLayer:
    def __init__(self, root: Path, roots: Optional[List[str]] = None):
        self.root = Path(root).resolve()
        self.scopes: Dict[str, Path] = {}
        self.shadowed: List[Path] = []  # области с тем же именем, перекрытые более приоритетным корнем
        for rel in roots or DEFAULT_ROOTS:
            base = self.root / rel
            if not base.is_dir():
                continue
            for cfg in sorted(base.rglob("scope.yml")):
                if any(part.startswith("_") for part in cfg.relative_to(self.root).parts):
                    continue  # заготовки вроде engagements/_TEMPLATE
                name = _load_yaml(cfg).get("scope") or cfg.parent.name
                if name in self.scopes:
                    self.shadowed.append(cfg.parent)
                else:
                    self.scopes[name] = cfg.parent
        self._cache: Dict[str, Scope] = {}

    # ---------- загрузка ----------
    def scope(self, name: str) -> Scope:
        if name in self._cache:
            return self._cache[name]
        if name not in self.scopes:
            known = ", ".join(sorted(self.scopes)) or "нет"
            raise SemanticError(f"неизвестная область «{name}». Известные: {known}")
        path = self.scopes[name]
        config = _load_yaml(path / "scope.yml")
        models: Dict[str, dict] = {}
        measures: Dict[str, tuple] = {}
        metrics: Dict[str, dict] = {}
        for rel in config.get("semantic", []):
            spec = _load_yaml(self.root / rel)
            for model in spec.get("semantic_models", []) or []:
                if model["name"] in models:
                    raise SemanticError(f"модель «{model['name']}» описана дважды ({rel})")
                models[model["name"]] = model
                for measure in model.get("measures", []) or []:
                    if measure["name"] in measures:
                        raise SemanticError(f"мера «{measure['name']}» описана дважды ({rel})")
                    measures[measure["name"]] = (model, measure)
            for metric in spec.get("metrics", []) or []:
                if metric["name"] in metrics:
                    raise SemanticError(f"метрика «{metric['name']}» описана дважды ({rel})")
                metrics[metric["name"]] = metric
        extra = path / "calcs.yml"  # производные метрики конкретного проекта
        if extra.is_file():
            for metric in _load_yaml(extra).get("metrics", []) or []:
                if metric["name"] in metrics:
                    raise SemanticError(f"метрика «{metric['name']}» из calcs.yml уже есть в общем слое")
                metrics[metric["name"]] = metric
        scope = Scope(name, path, config, models, measures, metrics)
        self._cache[name] = scope
        return scope

    # ---------- запросы ----------
    def query_ref(self, ref: str) -> Result:
        m = QUERY_RE.match(ref.strip())
        if not m:
            raise SemanticError(f"запрос должен быть вида <область>/<метрика>@<период>[?basis=...], получено: {ref}")
        return self.query(m.group("scope"), m.group("metric"), m.group("period"), m.group("basis"))

    def query(self, scope_name: str, metric: str, period: str, basis: Optional[str] = None) -> Result:
        scope = self.scope(scope_name)
        value, unit, formula, inputs = self._metric(scope, metric, period, basis, depth=0)
        mdef = scope.metrics[metric]
        if unit.kind == "money":
            display_value = value / scope.reporting_scale
            display_unit = scope.unit_label or (unit.currency or "")
        else:
            display_value = value
            display_unit = {"x": "x", "percent": "%", "hours": "ч", "count": "шт."}.get(unit.kind, "")
        return Result(
            scope=scope_name, metric=metric, period=period, basis=basis or "audited", value=value, unit=unit,
            display_value=display_value, display_unit=display_unit, formula=formula, inputs=inputs,
            label=mdef.get("label", metric),
        )

    def _metric(self, scope: Scope, name: str, period: str, basis: Optional[str], depth: int):
        if depth > 20:
            raise SemanticError("слишком глубокая вложенность метрик (цикл?)")
        if name not in scope.metrics:
            raise SemanticError(f"метрики «{name}» нет в слое области «{scope.name}». Смотрите semantic/INDEX.md")
        mdef = scope.metrics[name]
        mtype = mdef.get("type", "simple")
        params = mdef.get("type_params", {}) or {}
        if mtype == "simple":
            value, unit, inputs = self._measure(scope, params["measure"], period, basis)
            return value, unit, params["measure"], inputs
        if mtype == "derived":
            values, inputs, units = {}, [], []
            for dep in params.get("metrics", []):
                v, u, _, inp = self._metric(scope, dep, period, basis, depth + 1)
                values[dep] = v
                units.append(u)
                inputs.extend(inp)
            value = safe_eval(params["expr"], values)
            return value, self._derived_unit(mdef, units), params["expr"], inputs
        if mtype == "ratio":
            num, nu, _, ni = self._metric(scope, params["numerator"], period, basis, depth + 1)
            den, du, _, di = self._metric(scope, params["denominator"], period, basis, depth + 1)
            if den == 0:
                raise SemanticError(f"знаменатель {params['denominator']} равен нулю")
            kind = mdef.get("unit", "x")
            value = num / den * (100 if kind == "percent" else 1)
            formula = f"{params['numerator']} / {params['denominator']}" + (" × 100" if kind == "percent" else "")
            return value, Unit(kind=kind), formula, ni + di
        raise SemanticError(f"тип метрики «{mtype}» не поддерживается (simple, derived, ratio)")

    @staticmethod
    def _derived_unit(mdef: dict, units: List[Unit]) -> Unit:
        declared = mdef.get("unit")
        if declared and declared != "money":
            return Unit(kind=declared)
        currencies = {u.currency for u in units if u.kind == "money" and u.currency}
        if len(currencies) > 1:
            raise SemanticError(f"в метрике {mdef['name']} смешаны валюты: {', '.join(sorted(currencies))}")
        return Unit(kind="money", currency=next(iter(currencies), None))

    def _measure(self, scope: Scope, name: str, period: str, basis: Optional[str]):
        if name not in scope.measures:
            raise SemanticError(f"меры «{name}» нет в моделях области «{scope.name}»")
        model, mdef = scope.measures[name]
        kind = model.get("kind", "table")
        if kind == "fact_registry":
            return self._fact_measure(scope, model, mdef, period, basis)
        if kind == "table":
            return self._table_measure(scope, model, mdef, period)
        raise SemanticError(f"вид модели «{kind}» не поддерживается")

    def _fact_measure(self, scope: Scope, model: dict, mdef: dict, period: str, basis: Optional[str]):
        path = scope.data_path(model["source"])
        want_basis = mdef.get("basis") or basis or (model.get("defaults", {}) or {}).get("basis", "audited")
        fact = mdef.get("fact", mdef["name"])
        rows = [r for r in _read_csv(path) if r.get("metric") == fact and r.get("basis") == want_basis
                and (period == "all" or r.get("period") == period)]
        if not rows:
            raise MissingData(f"нет факта «{fact}» за {period} (база {want_basis}) в {path.relative_to(self.root)}")
        agg = mdef.get("agg", "single")
        if agg == "single" and len(rows) > 1:
            ids = ", ".join(r.get("id", "?") for r in rows)
            raise ConflictingData(f"несколько фактов «{fact}» за {period} (база {want_basis}): {ids}")
        currencies = {r.get("currency") for r in rows}
        if len(currencies) > 1:
            raise SemanticError(f"факты «{fact}» в разных валютах: {', '.join(sorted(currencies))}")
        inputs, total = [], 0.0
        for r in rows:
            where = f"{path.name}:{r.get('id')}"
            v = _num(r["value"], where) * _num(r.get("scale") or "1", where)
            total += v
            inputs.append(Input(name=mdef["name"], value=v, source=f"{r['source']}#{r['locator']}",
                                fact_id=r.get("id"), note=r.get("note", "")))
        return total, Unit(kind="money", currency=currencies.pop() or None), inputs

    def _table_measure(self, scope: Scope, model: dict, mdef: dict, period: str):
        path = scope.data_path(model["source"])
        rel = path.relative_to(self.root).as_posix()
        rows = _read_csv(path)
        pcol = model.get("period_column")
        if pcol and period != "all":
            rows = [r for r in rows if r.get(pcol, "").startswith(period)]
        rows = [r for r in rows if _row_passes(r, mdef.get("filter"))]
        if not rows:
            raise MissingData(f"нет строк для меры «{mdef['name']}» за {period} в {rel}")
        col = mdef["column"]
        key = model.get("key") or next(iter(rows[0]))
        agg = mdef.get("agg", "sum")
        inputs = [Input(name=mdef["name"], value=(0.0 if agg == "count" else _num(r[col], rel)),
                        source=f"{rel}#{r.get(key, '')}:{col}") for r in rows]
        vals = [i.value for i in inputs]
        funcs = {"sum": sum, "mean": statistics.mean, "median": statistics.median, "min": min, "max": max,
                 "count": len}
        if agg not in funcs:
            raise SemanticError(f"агрегат «{agg}» не поддерживается")
        value = float(funcs[agg](vals))
        unit_kind = mdef.get("unit", "number")
        currency = mdef.get("currency")
        if unit_kind in ("EUR", "USD", "RUB", "KZT", "GBP", "CHF") or currency:
            return value, Unit(kind="money", currency=currency or unit_kind), inputs
        return value, Unit(kind=unit_kind), inputs

    # ---------- справка ----------
    def describe(self, scope_name: str) -> List[dict]:
        scope = self.scope(scope_name)
        return [{"name": n, "label": m.get("label", n), "type": m.get("type", "simple"),
                 "description": m.get("description", "")} for n, m in sorted(scope.metrics.items())]

    def assumption(self, scope_name: str, assumption_id: str) -> dict:
        scope = self.scope(scope_name)
        path = scope.data_path("assumptions")
        for row in _read_csv(path):
            if row.get("id") == assumption_id:
                return row
        raise MissingData(f"нет допущения {assumption_id} в {path.relative_to(self.root)}")

    def source_files(self, result: Result) -> List[str]:
        """Физические файлы, из которых взяты входы метрики (для проверки «таблиц» в eval)."""
        files = []
        for inp in result.inputs:
            f = inp.source.split("#", 1)[0]
            if f not in files:
                files.append(f)
        return files
