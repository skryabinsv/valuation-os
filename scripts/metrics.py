#!/usr/bin/env python3
"""Семантический слой: запрос метрик с происхождением каждого входа.

Агент не пишет SQL и не считает в уме. Он запрашивает метрику, слой находит факты и считает.

Примеры:
    python3 scripts/metrics.py scopes
    python3 scripts/metrics.py list alfa
    python3 scripts/metrics.py query alfa/ebitda@2025
    python3 scripts/metrics.py query alfa/revenue@2025?basis=management --json

Если нужного факта нет, команда завершится с кодом 2 и сообщением «нет факта …».
Это сигнал сказать владельцу «Нет в источниках» и предложить запрос данных, а не подставлять оценку.
"""
import argparse
import json
import sys

from _path import ROOT
from vos.numbers import format_number
from vos.semantic import ConflictingData, MissingData, SemanticError, SemanticLayer


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scopes", help="список областей (проекты, практика)")
    p_list = sub.add_parser("list", help="метрики области")
    p_list.add_argument("scope")
    p_q = sub.add_parser("query", help="посчитать метрику: <область>/<метрика>@<период>[?basis=...]")
    p_q.add_argument("ref")
    p_q.add_argument("--json", action="store_true")
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args()

    layer = SemanticLayer(args.root)
    try:
        if args.cmd == "scopes":
            for name, path in sorted(layer.scopes.items()):
                print(f"{name}\t{path.relative_to(layer.root)}")
            for path in layer.shadowed:
                print(f"(перекрыта областью с тем же именем) {path.relative_to(layer.root)}")
            return 0
        if args.cmd == "list":
            for m in layer.describe(args.scope):
                print(f"{m['name']:<32} {m['type']:<8} {m['label']}")
            return 0
        res = layer.query_ref(args.ref)
    except MissingData as exc:
        print(f"НЕТ ДАННЫХ: {exc}", file=sys.stderr)
        return 2
    except ConflictingData as exc:
        print(f"КОНФЛИКТ ДАННЫХ: {exc}", file=sys.stderr)
        return 3
    except SemanticError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(res.as_dict(), ensure_ascii=False, indent=2))
        return 0
    decimals = 0 if res.unit.kind == "money" else 2
    print(f"{res.label} ({res.scope}, {res.period}, база {res.basis}): "
          f"{format_number(res.display_value, decimals)} {res.display_unit}")
    print(f"Формула: {res.formula}")
    print("Входы (в абсолютных единицах):")
    for inp in res.inputs:
        fid = f"{inp.fact_id} " if inp.fact_id else ""
        shown = format_number(inp.value, 0 if float(inp.value).is_integer() else 2)
        print(f"  - {fid}{inp.name} = {shown} ← [src:{inp.source}]" + (f" ({inp.note})" if inp.note else ""))
    print(f"Цитата для текста: {res.citation}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
