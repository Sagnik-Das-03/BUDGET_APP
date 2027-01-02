"""A model that ends its JSON early despite the grammar (the Gemma web build,
for "total income this year", left off its last field and the closing brace):
what it wrote is read, and Ask answers instead of "Couldn't understand"."""
import json
from types import SimpleNamespace

import pytest

from app.llm import router as router_module
from app.llm.router import LLMRouter, _close_json

GEMMA = ('{\n  "categories": [\n    "Salary"\n  ],\n  "exclude_categories": [\n    "Food",\n    "Rent"\n  ],\n'
         '  "transaction_type": "Income",\n  "range_type": "this_year",\n  "range_n": 1,\n  "aggregation": "sum"')


@pytest.mark.parametrize("cut, read", [
    (GEMMA, {"categories": ["Salary"], "exclude_categories": ["Food", "Rent"], "transaction_type": "Income",
             "range_type": "this_year", "range_n": 1, "aggregation": "sum"}),
    ('{"categories": ["Food", "Rent",\n', {"categories": ["Food", "Rent"]}),
    ('{"keyword": "a \\"quoted\\" [name]", ', {"keyword": 'a "quoted" [name]'}),
])
def test_a_reply_cut_after_a_whole_value_is_closed(cut, read):
    assert json.loads(_close_json(cut)) == read


@pytest.mark.parametrize("cut", ['{"keyword": "half a na', '{"range_n":', '{"rang', "not json", '{"a": 1}}'])
def test_nothing_whole_to_keep_is_not_guessed(cut):
    assert _close_json(cut) is None


def test_complete_json_reads_a_reply_ended_early(monkeypatch):
    monkeypatch.setattr(router_module, "litert_lm", SimpleNamespace(ResponseFormat=SimpleNamespace(json=lambda schema: None)))
    r = LLMRouter()
    monkeypatch.setattr(r, "model_for", lambda task: "m")
    monkeypatch.setattr(r, "_raw_complete", lambda *a, **k: GEMMA)
    assert r.complete_json("query_parse", "total income this year", schema={})["range_type"] == "this_year"
    monkeypatch.setattr(r, "_raw_complete", lambda *a, **k: '{"range_n":')
    with pytest.raises(json.JSONDecodeError):
        r.complete_json("query_parse", "q", schema={})
