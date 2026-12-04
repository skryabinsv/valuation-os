#!/usr/bin/env python3
"""Качество поиска на размеченном наборе вопросов (уровень файлов).

Адаптация scripts/evaluate_retrieval.py из skryabinsv/production-agentic-rag-course:
вместо HTTP API — локальный поиск scripts/retrieve.py, вместо arXiv id — пути файлов.

    python3 scripts/evaluate_retrieval.py --golden evals/golden_set.example.jsonl
    python3 scripts/evaluate_retrieval.py --golden evals/my_set.jsonl --k 3 --modes bm25 bm25+index --output report.json

Формат golden set (JSONL): {"id": "q01", "query": "...", "relevant_files": ["kb/methodology/net-debt.md"]}
Вопросы без relevant_files (например, «данных нет») в оценке поиска пропускаются.
Режим bm25+index показывает, помогает ли index.md: сравните со строкой bm25.
"""
import argparse
import json
import sys
from pathlib import Path

from _path import ROOT
from vos.evalmetrics import retrieval_scores
from vos.retrieval import Retriever, default_roots


def load_golden(path: Path):
    items = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        item = json.loads(line)
        if not item.get("query"):
            raise ValueError(f"{path}:{n}: нет поля query")
        items.append(item)
    return items


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--golden", type=Path, required=True)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--modes", nargs="+", default=["bm25", "bm25+index"], choices=["bm25", "bm25+index"])
    ap.add_argument("--roots", nargs="+")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--min-recall", type=float, default=None, help="порог recall@k для кода выхода (CI)")
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()

    root = Path(args.root)
    golden = [g for g in load_golden(args.golden) if g.get("relevant_files")]
    if not golden:
        print("В наборе нет вопросов с relevant_files.")
        return 1
    # По умолчанию ищем там, куда указывают relevant_files набора (демо-набор → demo/)
    inferred = []
    for g in golden:
        for f in g["relevant_files"]:
            top = f.split("/", 1)[0]
            if top not in inferred:
                inferred.append(top)
    roots = args.roots or inferred or default_roots(root)
    report = {}
    for mode in args.modes:
        retriever = Retriever(root, roots, use_index=(mode == "bm25+index"))
        per_query = []
        for item in golden:
            files = [h.path for h in retriever.search(item["query"], k=max(args.k, 10))]
            scores = retrieval_scores(files, item["relevant_files"], args.k)
            per_query.append({"id": item.get("id"), "query": item["query"], "top": files[: args.k], **scores})
        keys = [k for k in per_query[0] if k not in ("id", "query", "top")]
        metrics = {k: sum(q[k] for q in per_query) / len(per_query) for k in keys}
        report[mode] = {"num_queries": len(per_query), "metrics": metrics, "per_query": per_query}

    names = list(next(iter(report.values()))["metrics"])
    print(f"\nОценка поиска: {len(golden)} вопросов, уровень файлов, k={args.k}, корни: {', '.join(roots)}\n")
    print("| режим | " + " | ".join(names) + " |")
    print("|---|" + "---|" * len(names))
    for mode, data in report.items():
        print(f"| {mode} | " + " | ".join(f"{data['metrics'][m]:.3f}" for m in names) + " |")
    worst = [q for q in report[args.modes[-1]]["per_query"] if q[f"hit_rate@{args.k}"] == 0]
    if worst:
        print("\nНе найдено в top-k:")
        for q in worst:
            print(f"  {q['id']}: {q['query']} → {q['top'][:3]}")
    if len(golden) < 30:
        print(f"\nЗамечание: {len(golden)} вопросов мало для устойчивых выводов; соберите 30–100 своих.")
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nПолный отчёт: {args.output}")
    if args.min_recall is not None:
        recall = report[args.modes[-1]]["metrics"][f"recall@{args.k}"]
        return 0 if recall >= args.min_recall else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
