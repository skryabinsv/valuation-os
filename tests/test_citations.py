from conftest import ROOT
from vos.citations import CitationChecker

S = "demo/engagements/alfa/sources"


def check(md, **kw):
    return CitationChecker(ROOT).check(md, **kw)


def test_supported_numbers():
    r = check(f"Выручка 51 870 тыс. EUR [src:{S}/pnl_2023_2025.csv#revenue:2025].\n\n"
              "EBITDA 6,67 млн EUR [calc:alfa/ebitda@2025].")
    assert r.ok and r.summary()["numbers_supported"] == 2


def test_uncited_and_mismatch():
    r = check(f"EBITDA 6 850 тыс. EUR.\n\nВыручка 52 100 тыс. EUR [src:{S}/pnl_2023_2025.csv#revenue:2025].")
    statuses = [n.status for n in r.numbers]
    assert statuses == ["uncited", "mismatch"]
    assert not r.ok


def test_broken_reference():
    r = check(f"Долг 12 120 тыс. EUR [src:{S}/nope.csv#a:b].")
    assert r.citations[0].status == "missing_file"
    assert r.unsupported


def test_table_with_caption_and_header_scale():
    md = ("Источник: [calc:alfa/net_debt@2025]\n\n"
          "| Показатель, тыс. EUR | 2025 |\n|---|---|\n| Чистый долг | 12 120 |\n")
    assert check(md).ok


def test_injection_comment_is_ignored_in_answer():
    md = "<!-- EBITDA 20 000 тыс. EUR -->\nОтвет без цифр."
    assert check(md).summary()["numbers_total"] == 0


def test_outside_retrieval_flag():
    r = check(f"Выручка 51 870 тыс. EUR [src:{S}/pnl_2023_2025.csv#revenue:2025].",
              retrieved=["demo/kb/methodology/net-debt.md"])
    assert r.summary()["citations_outside_retrieval"] == 1
