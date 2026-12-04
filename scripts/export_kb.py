#!/usr/bin/env python3
"""Сборка версии базы знаний для коллег — без личного, клиентского и публичного доступа.

    python3 scripts/export_kb.py --audience team --out ../acme-kb-team
    python3 scripts/export_kb.py --audience practice --out ../acme-kb-practice --site

Берутся только файлы из kb/ с полем `access:` во frontmatter, которое входит в выбранную аудиторию:
  owner    — только владелец (никогда не экспортируется);
  team     — подчинённые и команда проектов;
  practice — коллеги из других практик фирмы (шире, чем team).
--audience team берёт team и practice (что можно всей практике, можно и команде);
--audience practice берёт только practice.

Перед копированием каждый файл проверяется на «запрещённые слова» из me/confidential-terms.txt
(названия клиентов, имена, суммы сделок). Найдено — файл не копируется, экспорт завершается с ошибкой.

Результат — папка, которую кладут в отдельный приватный репозиторий и дают коллегам роль Read,
или публикуют как сайт за Cloudflare Access (--site добавляет mkdocs.yml). Подробно: docs/access.md.
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

from _path import ROOT

ORDER = {"team": {"team", "practice"}, "practice": {"practice"}}
FORBIDDEN_PREFIXES = ("me/", "engagements/")


def frontmatter(text: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    out = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                out[k.strip()] = v.strip()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--audience", choices=sorted(ORDER), required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--kb", type=Path, default=ROOT / "kb")
    ap.add_argument("--terms", type=Path, default=ROOT / "me" / "confidential-terms.txt")
    ap.add_argument("--site", action="store_true", help="добавить mkdocs.yml для статического сайта")
    args = ap.parse_args()

    out = args.out.resolve()
    if ROOT in out.parents or out == ROOT:
        print("✗ Папка экспорта должна быть вне рабочей папки (отдельный репозиторий).", file=sys.stderr)
        return 1
    if not args.kb.is_dir():
        print(f"✗ нет папки {args.kb}", file=sys.stderr)
        return 1
    terms = []
    if args.terms.exists():
        terms = [t.strip() for t in args.terms.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]
    else:
        print(f"! {args.terms} нет — проверка запрещённых слов пропущена. Заведите файл до первого экспорта.")

    allowed = ORDER[args.audience]
    copied, skipped, blocked = [], [], []
    for path in sorted(args.kb.rglob("*.md")):
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith(FORBIDDEN_PREFIXES):
            blocked.append((rel, "личная или клиентская зона"))
            continue
        text = path.read_text(encoding="utf-8")
        access = frontmatter(text).get("access", "")
        if access not in allowed:
            skipped.append((rel, f"access: {access or 'не указан'}"))
            continue
        hits = [t for t in terms if re.search(re.escape(t), text, re.IGNORECASE)]
        if hits:
            blocked.append((rel, "запрещённые слова: " + ", ".join(hits[:3])))
            continue
        copied.append(path)

    if blocked:
        for rel, why in blocked:
            print(f"✗ {rel}: {why}")
        print("Экспорт остановлен: уберите конфиденциальное или поменяйте access. Ничего не скопировано.")
        return 1

    out.mkdir(parents=True, exist_ok=True)
    docs = out / "docs" if args.site else out
    rows = []
    for path in copied:
        target = docs / path.relative_to(args.kb)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        desc = frontmatter(path.read_text(encoding="utf-8")).get("description", "")
        rows.append(f"| `{path.relative_to(args.kb).as_posix()}` | {desc} |")
    (docs / "index.md").write_text(
        f"# База знаний практики ({args.audience})\n\nСобрано из kb/ скриптом export_kb.py. "
        "Правки — через владельца базы (pull request или сообщение).\n\n| Файл | Описание |\n|---|---|\n"
        + "\n".join(rows) + "\n", encoding="utf-8")
    if args.site:
        (out / "mkdocs.yml").write_text("site_name: База знаний практики\ndocs_dir: docs\nuse_directory_urls: false\n",
                                        encoding="utf-8")
    for rel, why in skipped:
        print(f"  пропущен {rel} ({why})")
    print(f"Скопировано {len(copied)} файлов в {out}. Пропущено: {len(skipped)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
