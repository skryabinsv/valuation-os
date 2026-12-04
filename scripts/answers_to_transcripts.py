#!/usr/bin/env python3
"""Экзамен в чате → транскрипты для оценки.

Если харнес не умеет запускаться из командной строки, помощник отвечает на вопросы evals/exam.md
в файле, где каждый ответ начинается с заголовка «## q09» и т.п. Этот скрипт превращает файл
в transcripts.jsonl, который понимает scripts/evaluate_answers.py.

    python3 scripts/answers_to_transcripts.py evals/runs/exam-2026-12-04/answers.md
    python3 scripts/evaluate_answers.py --golden evals/golden_set.example.jsonl \
        --transcripts evals/runs/exam-2026-12-04/transcripts.jsonl --only-answered --verbose
"""
import argparse
import json
import re
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("answers", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    text = args.answers.read_text(encoding="utf-8")
    parts = re.split(r"^##\s+(q\d+)\s*$", text, flags=re.MULTILINE)
    out = args.out or args.answers.with_name("transcripts.jsonl")
    rows = []
    for i in range(1, len(parts), 2):
        rows.append({"id": parts[i], "answer": parts[i + 1].strip(), "tool_calls": [], "retrieved_files": None,
                     "harness": "chat", "run_id": args.answers.parent.name})
    if not rows:
        print("Не найдено ни одного заголовка вида «## q09».", file=sys.stderr)
        return 1
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(rows)} ответов → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
