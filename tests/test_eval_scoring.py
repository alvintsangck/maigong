"""The eval's grader must itself be right, so it gets its own tests."""

import json
import re

import pytest

from app import extract
from evals import run_eval
from evals.scoring import normalise_name, normalise_unit, score_case, summarise

EXPECTED = {
    "existing_items": [
        {"id": 1, "name": "米", "unit": "kg"},
        {"id": 4, "name": "豉油", "unit": "支"},
    ],
    "items": [
        {"name": "米", "aliases": ["jasmine rice"], "quantity": 8, "unit": "kg", "matches": "米"},
        {"name": "豉油", "aliases": ["生抽"], "quantity": 1, "unit": "支", "matches": "豉油"},
        {"name": "牛奶", "quantity": 2, "unit": "盒", "unit_aliases": ["支"], "matches": None},
        {"name": "麵包", "quantity": 1, "unit": "個", "matches": None, "optional": True},
    ],
}


def pred(name, qty, unit, mid=None):
    return {"name": name, "quantity": qty, "unit": unit, "matched_item_id": mid}


def test_normalise_name_drops_case_spaces_and_pack_sizes():
    assert normalise_name("JASMINE RICE 8KG") == "jasminerice"
    assert normalise_name("廁紙 10卷裝") == "廁紙"
    assert normalise_name("Ｅｇｇｓ") == "eggs"
    assert normalise_unit("公斤") == "kg" and normalise_unit("KG") == "kg"


def test_perfect_prediction():
    s = score_case(
        "c",
        EXPECTED,
        [
            pred("JASMINE RICE 8KG", 8, "KG", 1),
            pred("生抽", 1, "支", 4),
            pred("牛奶", 2, "支"),
        ],
    )
    assert (s.tp, s.fp, s.fn) == (3, 0, 0)
    assert all(p.quantity_ok and p.unit_ok and p.match_ok for p in s.pairs)
    assert s.missed == []  # 麵包 is optional


def test_pairs_by_link_when_name_differs():
    s = score_case("c", EXPECTED, [pred("茉莉香米", 8, "kg", 1)])
    assert s.pairs[0].how == "link"
    assert [e["name"] for e in s.missed] == ["豉油", "牛奶"]


def test_counts_invented_missed_and_wrong_quantity():
    s = score_case(
        "c",
        EXPECTED,
        [
            pred("米", 5, "kg", 1),  # wrong quantity
            pred("膠袋", 1, "個"),  # invented
            pred("豉油", 1, "支", None),  # found but not linked
        ],
    )
    assert (s.tp, s.fp, s.fn) == (2, 1, 1)
    rice, soy = s.pairs
    assert not rice.quantity_ok and rice.match_ok
    assert soy.quantity_ok and not soy.match_ok

    summary = summarise([s])
    assert summary.precision == 2 / 3 and summary.recall == 2 / 3
    assert summary.quantity_accuracy == 0.5


def test_each_expected_item_is_used_once():
    s = score_case("c", EXPECTED, [pred("米", 8, "kg", 1), pred("米", 8, "kg", 1)])
    assert s.tp == 1 and s.fp == 1


def test_empty_prediction_scores_zero_recall():
    summary = summarise([score_case("c", EXPECTED, [])])
    assert summary.recall == 0 and summary.precision is None


def test_runner_end_to_end_with_fake_extractor(tmp_path):
    out = tmp_path / "results"
    assert (
        run_eval.main(
            [
                "--dry-run",
                "--out",
                str(out),
                "--config",
                "x=claude-opus-5-5,v1",
                "--config",
                "local=qwen3-vl:8b-instruct",
            ]
        )
        == 0
    )
    (run_dir,) = out.iterdir()
    report = (run_dir / "report.md").read_text(encoding="utf-8")
    assert "| **F1** (name match) |" in report and "invented **膠袋**" in report

    saved = json.loads((run_dir / "predictions.json").read_text(encoding="utf-8"))
    assert saved["x"]["config"]["prompt"] == "v1"
    assert saved["x"]["config"]["provider"] == "claude"
    assert (
        saved["local"]["config"]["provider"] == "ollama"
        and saved["local"]["config"]["effort"] is None
    )
    assert "$0 local" in report

    assert run_eval.main(["--rescore", str(run_dir / "predictions.json"), "--out", str(out)]) == 0


@pytest.mark.parametrize(
    "folder", ["cases", "holdout", "holdout2", "holdout3", "holdout4", "holdout5"]
)
def test_sample_cases_are_well_formed(folder):
    cases = run_eval.load_cases(run_eval.EVALS_DIR / folder)
    assert len(cases) >= 3
    for case in cases:
        ids = {i["id"] for i in case.expected["existing_items"]}
        names = {i["name"] for i in case.expected["existing_items"]}
        assert ids and case.expected["kind"] in ("receipt", "shelf")
        for item in case.expected["items"]:
            assert item.get("matches") in names | {None}, (case.name, item)


@pytest.mark.parametrize(
    "folder", ["cases", "holdout", "holdout2", "holdout3", "holdout4", "holdout5"]
)
def test_v3_prompt_does_not_name_products_from_the_eval(folder):
    """v2's examples repeat lines from evals/cases; v3 must not leak answers."""
    prompt = extract.PROMPTS["v3"].casefold()
    for case in run_eval.load_cases(run_eval.EVALS_DIR / folder):
        for item in case.expected["items"]:
            for name in [item["name"], *item.get("aliases", [])]:
                # whole words for English, so "price" does not count as "rice"
                pattern = rf"(?<![a-z]){re.escape(name.casefold())}(?![a-z])"
                assert not re.search(pattern, prompt), (case.name, name)
