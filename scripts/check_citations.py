#!/usr/bin/env python3
"""Шаг «проверка»: каждая цифра черновика должна совпасть с процитированным источником.

    python3 scripts/check_citations.py drafts/memo.md
    python3 scripts/check_citations.py answer.md --retrieved retrieved.json --json > verification.json

Код выхода 0 — все цифры подтверждены и все ссылки разрешились; 1 — есть проблемы.
--retrieved: JSON-список файлов, найденных на шаге поиска. Ссылка на файл вне этого списка
помечается: ответ должен опираться только на найденное.
"""
import argparse
import json
import sys
from pathlib import Path

from _path import ROOT
from vos.citations import CitationChecker

STATUS = {"supported": "OK", "uncited": "НЕТ ИСТОЧНИКА", "mismatch": "НЕ СОВПАДАЕТ"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="markdown-файл с ответом или черновиком; '-' — stdin")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--retrieved", help="JSON-файл со списком найденных файлов")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    retrieved = json.loads(Path(args.retrieved).read_text(encoding="utf-8")) if args.retrieved else None
    if isinstance(retrieved, dict):
        retrieved = retrieved.get("files") or [h["path"] for h in retrieved.get("hits", [])]
    report = CitationChecker(Path(args.root)).check(text, retrieved=retrieved)

    if args.json:
        print(json.dumps({
            "ok": report.ok,
            "summary": report.summary(),
            "numbers": [n.__dict__ for n in report.numbers],
            "citations": [{"label": c.label, "status": c.status, "detail": c.detail,
                           "in_retrieved": c.in_retrieved} for c in report.citations],
            "warnings": report.warnings,
        }, ensure_ascii=False, indent=2))
    else:
        s = report.summary()
        print(f"Цифр: {s['numbers_total']}, подтверждено: {s['numbers_supported']}, "
              f"без источника: {s['numbers_uncited']}, не совпадает: {s['numbers_mismatch']}")
        print(f"Ссылок: {s['citations_total']}, разрешилось: {s['citations_valid']}, "
              f"без локатора: {s['citations_without_locator']}, вне найденного: {s['citations_outside_retrieval']}")
        for n in report.unsupported:
            print(f"  ✗ {n.raw} {n.unit_text[:10]} — {STATUS[n.status]}: {n.detail}" + (f" {n.citation}" if n.citation else ""))
        for c in report.citations:
            if c.status != "ok":
                print(f"  ✗ {c.label}: {c.detail}")
            elif c.in_retrieved is False:
                print(f"  ! {c.label}: файл не был найден на шаге поиска")
        for w in report.warnings:
            print(f"  ! {w}")
        print("ИТОГ: " + ("все цифры подтверждены" if report.ok else "есть неподтверждённые цифры или битые ссылки"))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
