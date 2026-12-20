"""Score one prediction against one hand-labelled expected.json.

Everything here is plain Python with no API calls, so it is fast, free and
unit-tested (tests/test_eval_scoring.py). The grader deliberately does NOT
reuse the app's own matching code: if both shared a bug, the eval could not
catch it.

How a predicted item is paired with an expected item, in order:
  1. by name: normalised predicted name equals the expected name or one of its
     aliases;
  2. by link: for items you already own, the model pointed at the right
     existing item (matched_item_id), even if it named it differently.
Each expected item can be used once. Anything left over on the predicted side
is "invented"; anything left over on the expected side is "missed".
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Pack sizes printed on receipts ("8KG", "10PC", "10卷裝") say nothing about
# which product it is, so drop them before comparing names.
_SIZE = re.compile(r"\d+(\.\d+)?\s*(kg|g|ml|l|pcs?|pk|卷裝|隻裝|包裝|裝)", re.IGNORECASE)
_NOT_WORD = re.compile(r"[\W_]+", re.UNICODE)

_UNIT_SYNONYMS = {
    "公斤": "kg", "千克": "kg", "kgs": "kg", "kilo": "kg",
    "枝": "支", "樽": "瓶", "l": "公升", "litre": "公升", "liter": "公升",
    "pc": "個", "pcs": "個", "piece": "個",
}

QTY_TOLERANCE = 0.01


def normalise_name(name: str) -> str:
    """'JASMINE RICE 8KG' -> 'jasminerice', '廁紙 10卷裝' -> '廁紙'."""
    s = unicodedata.normalize("NFKC", name).casefold()
    s = _SIZE.sub("", s)
    return _NOT_WORD.sub("", s)


def normalise_unit(unit: str | None) -> str:
    s = unicodedata.normalize("NFKC", unit or "").casefold().strip()
    return _UNIT_SYNONYMS.get(s, s)


@dataclass
class Pair:
    expected: dict
    predicted: dict
    how: str  # "name" or "link"
    quantity_ok: bool
    unit_ok: bool
    match_ok: bool  # linked to the right existing item (or correctly to none)


@dataclass
class CaseScore:
    case: str
    pairs: list[Pair] = field(default_factory=list)
    missed: list[dict] = field(default_factory=list)
    invented: list[dict] = field(default_factory=list)
    error: str | None = None

    # counts used for both per-case and overall numbers
    @property
    def tp(self) -> int:
        return len(self.pairs)

    @property
    def fp(self) -> int:
        return len(self.invented)

    @property
    def fn(self) -> int:
        return len(self.missed)

    @property
    def f1(self) -> float | None:
        return f1(self.tp, self.fp, self.fn)


def ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def f1(tp: int, fp: int, fn: int) -> float | None:
    p, r = ratio(tp, tp + fp), ratio(tp, tp + fn)
    if p is None or r is None:
        return None
    return 0.0 if p + r == 0 else 2 * p * r / (p + r)


def score_case(case: str, expected: dict, predicted: list[dict]) -> CaseScore:
    """`predicted` is a list of dicts with name, quantity, unit, matched_item_id."""
    id_to_name = {i["id"]: i["name"] for i in expected.get("existing_items", [])}
    remaining = list(expected["items"])
    result = CaseScore(case=case)
    unpaired: list[dict] = []

    def take(pred: dict, how: str, exp: dict) -> None:
        remaining.remove(exp)
        linked_name = id_to_name.get(pred.get("matched_item_id"))
        result.pairs.append(
            Pair(
                expected=exp,
                predicted=pred,
                how=how,
                quantity_ok=abs(float(pred["quantity"]) - float(exp["quantity"])) <= QTY_TOLERANCE,
                unit_ok=normalise_unit(pred.get("unit"))
                in {normalise_unit(u) for u in [exp["unit"], *exp.get("unit_aliases", [])]},
                match_ok=linked_name == exp.get("matches"),
            )
        )

    # Pass 1: by name / alias
    for pred in predicted:
        key = normalise_name(pred["name"])
        exp = next(
            (
                e
                for e in remaining
                if key in {normalise_name(n) for n in [e["name"], *e.get("aliases", [])]}
            ),
            None,
        )
        if exp:
            take(pred, "name", exp)
        else:
            unpaired.append(pred)

    # Pass 2: by link to an existing item
    for pred in unpaired:
        linked_name = id_to_name.get(pred.get("matched_item_id"))
        exp = next((e for e in remaining if linked_name and e.get("matches") == linked_name), None)
        if exp:
            take(pred, "link", exp)
        else:
            result.invented.append(pred)

    # Items marked optional (genuinely ambiguous on the photo) are not "missed".
    result.missed = [e for e in remaining if not e.get("optional")]
    return result


@dataclass
class Summary:
    cases: int
    errors: int
    precision: float | None
    recall: float | None
    f1: float | None
    quantity_accuracy: float | None
    unit_accuracy: float | None
    match_accuracy: float | None
    missed: int
    invented: int


def summarise(scores: list[CaseScore]) -> Summary:
    """Micro-average: add up counts over all cases, then divide."""
    tp = sum(s.tp for s in scores)
    fp = sum(s.fp for s in scores)
    fn = sum(s.fn for s in scores)
    pairs = [p for s in scores for p in s.pairs]
    return Summary(
        cases=len(scores),
        errors=sum(1 for s in scores if s.error),
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        f1=f1(tp, fp, fn),
        quantity_accuracy=ratio(sum(p.quantity_ok for p in pairs), len(pairs)),
        unit_accuracy=ratio(sum(p.unit_ok for p in pairs), len(pairs)),
        match_accuracy=ratio(sum(p.match_ok for p in pairs), len(pairs)),
        missed=fn,
        invented=fp,
    )
