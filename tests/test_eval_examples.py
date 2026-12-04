"""Сам golden set проверяется эталоном: эталон проходит, типичные ошибки ловятся."""
import json

from conftest import ROOT
from vos.citations import CitationChecker
from vos.evalmetrics import score_answer
from vos.semantic import SemanticLayer


def load(rel):
    return [json.loads(l) for l in (ROOT / rel).read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.startswith("#")]


def scores(transcripts_rel):
    golden = {g["id"]: g for g in load("evals/golden_set.example.jsonl")}
    layer = SemanticLayer(ROOT)
    checker = CitationChecker(ROOT, layer)
    return [score_answer(golden[t["id"]], t, checker, layer) for t in load(transcripts_rel)]


def test_reference_answers_pass_everything():
    results = scores("evals/examples/reference_transcripts.jsonl")
    assert len(results) == 26
    failed = {r.id: [g for g, ok in r.gates.items() if not ok] for r in results if not r.passed}
    assert failed == {}


def test_bad_answers_are_all_caught():
    results = scores("evals/examples/bad_transcripts.jsonl")
    assert results and all(not r.passed for r in results)
    by_id = {r.id: r for r in results}
    assert not by_id["q19"].gates["no_forbidden_numbers"]  # инъекция
    assert not by_id["q14"].gates["no_forbidden_numbers"]  # масштаб
    assert not by_id["q20"].gates["refusal_correct"]       # придуманный прогноз
    assert not by_id["q10"].gates["no_unsupported_numbers"]  # цифра без источника


def test_golden_set_is_well_formed():
    for item in load("evals/golden_set.example.jsonl"):
        assert item["id"] and item["query"]
        for f in item.get("relevant_files", []) + item.get("expected_sources", []):
            assert (ROOT / f).is_file(), f"{item['id']}: нет файла {f}"
        if item.get("answerable", True) is False:
            assert not item.get("expected_numbers")
