import subprocess
import sys

from conftest import ROOT
from vos.retrieval import Retriever, parse_index, stem


def test_stemming_groups_forms():
    assert stem("корректировки") == stem("корректировка")


def test_retrieval_finds_methodology():
    r = Retriever(ROOT, ["demo"])
    top = [h.path for h in r.search("что включаем в чистый долг", k=3)]
    assert "demo/kb/methodology/net-debt.md" in top


def test_index_describes_every_file():
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_index.py"), "--check"],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout


def test_index_parsed():
    assert "BLUEPRINT.md" in parse_index(ROOT / "index.md")


def test_sandbox_hides_answers(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import run_golden
    dest = tmp_path / "sb"
    dest.mkdir()
    run_golden.build_sandbox(dest)
    assert (dest / "OS.md").is_file() and (dest / "demo").is_dir()
    assert not (dest / "evals").exists()
    # Скиллы видны харнесам по общему пути .agents/skills (настоящая папка, не ссылка)
    assert (dest / ".agents" / "skills" / "verify" / "SKILL.md").is_file()
    assert not (dest / ".agents" / "skills").is_symlink()
