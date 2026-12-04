#!/usr/bin/env python3
"""Защита от утечки: проверка перед коммитом.

    python3 scripts/privacy_guard.py --install   # поставить как git pre-commit hook
    python3 scripts/privacy_guard.py             # проверить проиндексированные (staged) файлы

Блокирует коммит, если:
  - в коммит попали файлы из me/ или engagements/ (личное и клиентское);
  - в kb/ есть .md без поля access во frontmatter или с access: owner;
  - в добавляемом тексте есть слова из me/confidential-terms.txt.
Демо-данные в demo/ вымышленные и разрешены.
"""
import argparse
import re
import subprocess
import sys

from _path import ROOT

HOOK = "#!/bin/sh\nexec python3 scripts/privacy_guard.py\n"


def staged():
    out = subprocess.run(["git", "-C", str(ROOT), "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
                         capture_output=True, text=True)
    return [f for f in out.stdout.splitlines() if f]


def staged_text(path: str) -> str:
    out = subprocess.run(["git", "-C", str(ROOT), "show", f":{path}"], capture_output=True)
    return out.stdout.decode("utf-8", errors="ignore")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", action="store_true")
    args = ap.parse_args()
    if args.install:
        hook = ROOT / ".git" / "hooks" / "pre-commit"
        if not hook.parent.is_dir():
            print("Нет .git/hooks — папка не под git.", file=sys.stderr)
            return 1
        hook.write_text(HOOK, encoding="utf-8")
        hook.chmod(0o755)
        print(f"Установлено: {hook}")
        return 0

    terms_file = ROOT / "me" / "confidential-terms.txt"
    terms = []
    if terms_file.exists():
        terms = [t.strip() for t in terms_file.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]
    problems = []
    for f in staged():
        if f.startswith(("me/", "engagements/")):
            problems.append(f"{f}: личная или клиентская зона не коммитится")
            continue
        text = staged_text(f)
        if f.startswith("kb/") and f.endswith(".md"):
            m = re.search(r"^access:\s*(\S+)", text[:1500], re.MULTILINE)
            if not m:
                problems.append(f"{f}: нет поля access во frontmatter (team | practice)")
            elif m.group(1) == "owner":
                problems.append(f"{f}: access: owner — такой файл место в me/, а не в kb/")
        if not f.startswith("demo/"):
            hits = [t for t in terms if re.search(re.escape(t), text, re.IGNORECASE)]
            if hits:
                problems.append(f"{f}: конфиденциальные слова: {', '.join(hits[:3])}")
    if problems:
        print("Коммит остановлен privacy_guard:")
        for p in problems:
            print(f"  ✗ {p}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
