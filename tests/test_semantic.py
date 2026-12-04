import pytest

from conftest import ROOT
from vos.semantic import MissingData, SemanticLayer, safe_eval, SemanticError


@pytest.fixture(scope="module")
def layer():
    return SemanticLayer(ROOT)


@pytest.mark.parametrize("ref,expected", [
    ("alfa/revenue@2025", 51_870_000),
    ("alfa/revenue@2025?basis=management", 52_100_000),
    ("alfa/ebitda@2025", 6_670_000),
    ("alfa/adjusted_ebitda@2025", 7_420_000),
    ("alfa/net_debt@2025", 12_120_000),
    ("alfa/median_ev_ebitda@2025", 7.8),
    ("alfa/ev_market_approach@2025", 57_876_000),
    ("alfa/equity_value_market_approach@2025", 45_756_000),
    ("practice/utilization@2026-11", 71.25),
    ("practice/fee_in_progress@all", 70_000),
])
def test_metrics(layer, ref, expected):
    assert layer.query_ref(ref).value == pytest.approx(expected)


def test_provenance_points_to_sources(layer):
    res = layer.query_ref("alfa/ebitda@2025")
    sources = {i.source for i in res.inputs}
    assert "demo/engagements/alfa/sources/pnl_2023_2025.csv#ebit:2025" in sources
    assert res.citation == "[calc:alfa/ebitda@2025]"


def test_missing_data_is_explicit(layer):
    with pytest.raises(MissingData):
        layer.query_ref("alfa/revenue@2026")


def test_safe_eval_rejects_code():
    assert safe_eval("a + abs(b)", {"a": 1, "b": -2}) == 3
    with pytest.raises(SemanticError):
        safe_eval("__import__('os')", {})
