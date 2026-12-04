#!/usr/bin/env python3
"""Шаг «поиск»: найти файлы и фрагменты, на которые можно опереться в ответе.

    python3 scripts/retrieve.py "что включаем в чистый долг"
    python3 scripts/retrieve.py "загрузка команды" --roots kb practice --k 3 --json > retrieved.json

По умолчанию ищет в kb/, engagements/, practice/ (или в demo/, если система ещё не развёрнута)
и усиливает файлы описаниями из index.md. Ответ строится только из найденного.
"""
import argparse
import json
import sys

from _path import ROOT
from vos.retrieval import Retriever, default_roots


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("query")
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--roots", nargs="+")
    ap.add_argument("--no-index", action="store_true", help="не использовать описания из index.md")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args()

    from pathlib import Path
    root = Path(args.root)
    retriever = Retriever(root, args.roots or default_roots(root), use_index=not args.no_index)
    hits = retriever.search(args.query, k=args.k)
    if args.json:
        print(json.dumps({"query": args.query, "files": [h.path for h in hits],
                          "hits": [{**h.__dict__, "citation": h.citation} for h in hits]},
                         ensure_ascii=False, indent=2))
        return 0
    if not hits:
        print("Ничего не найдено. Переформулируйте запрос или проверьте, что файл есть в базе.")
        return 1
    for i, h in enumerate(hits, 1):
        print(f"{i}. {h.path}  (строки {h.start}–{h.end}, score {h.score:.2f})  {h.citation}")
        print("   " + " ".join(h.snippet.split())[:220])
    return 0


if __name__ == "__main__":
    sys.exit(main())
