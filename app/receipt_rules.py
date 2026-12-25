"""Fixed rules applied to the model's answer for a receipt.

The model copies the receipt line well but multiplies pack sizes unreliably
and lists carrier bags as products, so code does both from source_text.
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

BAG_ZH = re.compile(
    r"(大|中|小|細|環保|塑膠|膠|背心|手挽|收費|即棄)*(購物袋|環保袋|膠袋|背心袋|手挽袋)(徵費|徵收費|收費|費)?"
)
BAG_EN = re.compile(
    r"((plastic|carrier|shopping|reusable|recycled|eco|small|large) )+bags?( (charge|levy|fee))?"
    r"|bag (charge|levy|fee)"
)

PIECES = "隻個粒片塊件條張"
OTHERS = "支枝樽瓶罐卷包盒杯對"
# 件 needs 裝, and 第/買/選 are ruled out, because of offers such as 第2件半價.
PACK_ZH = re.compile(
    rf"(?<![第買選\d])(\d+)\s*(?:([{PIECES}{OTHERS}])裝|([{PIECES.replace('件', '')}{OTHERS}]))"
)
PACK_EN = re.compile(r"(\d+)\s*(pcs?|pks?|packs?|ct|'s)(?![a-z])")
# "18S" is stricter than "18'S", because model numbers such as X5S look alike.
PACK_S = re.compile(r"(?<![a-z\d.-])(\d{1,3})(s)(?![a-z\d])")

COUNT = re.compile(r"(?<![a-z0-9])[x×*]\s*(\d+)(?![\d.])|(?<![\d.])(\d+)\s*[x×*](?![a-z0-9])")
PRICE = re.compile(r"-?\$?\s*\d+\.\d{1,2}(?!\d)")
WEIGHTS = {"kg", "g", "公斤", "克", "斤", "磅", "lb"}
VOLUMES = {"l", "ml", "公升", "毫升"}
LENGTHS = {"m", "cm", "公尺", "米", "厘米", "呎", "尺", "碼", "ft"}
MEASURES = WEIGHTS | VOLUMES | LENGTHS
# 米 is left out because it is also rice
SIZE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(kg|g|ml|l|cm|m|ft|公斤|克|公升|毫升|公尺|厘米|呎|尺|碼)(?![a-z])"
)
CONTAINERS = set("包盒箱袋排板")


class Pack(NamedTuple):
    size: int
    unit: str | None  # None when the receipt does not say what the pieces are
    loose: bool  # single pieces rather than smaller packs


def _plain(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold().replace("’", "'").strip()


def is_carrier_bag(line: str) -> bool:
    """True only when the whole line is a carrier bag, so 垃圾膠袋 is kept."""
    text = re.sub(r"\d+\s*[個隻](?!裝)", " ", _plain(line))
    if find_pack(text):  # a box of 100 plastic bags is stock
        return False
    text = COUNT.sub(" ", PRICE.sub(" ", text))
    text = re.sub(r"[^a-z\u4e00-\u9fff]+", " ", text).strip()
    return bool(BAG_ZH.fullmatch(text.replace(" ", "")) or BAG_EN.fullmatch(text))


def _pack_match(text: str) -> re.Match | None:
    zh = list(PACK_ZH.finditer(text))
    # "100片 10包裝" is 10 packs: the one marked 裝 is what was sold together
    marked = [m for m in zh if m[2]]
    return (
        (marked or [None])[-1] or PACK_EN.search(text) or PACK_S.search(text) or (zh or [None])[-1]
    )


def find_pack(line: str) -> Pack | None:
    m = _pack_match(_plain(line))
    if m is None or int(m[1]) < 2:
        return None
    if m.re is PACK_ZH:
        unit = m[2] or m[3]
        return Pack(int(m[1]), unit, unit in PIECES)
    return Pack(int(m[1]), None, m[2].startswith("pc"))


def find_count(text: str, m: re.Match, quantity: float) -> int | None:
    """Number bought, if the line shows it. m is the pack or weight printed on the line."""
    rest = text[: m.start()] + " " + text[m.end() :]
    if count := COUNT.search(rest):
        return int(count[1] or count[2])
    bare = re.fullmatch(r"(\d{1,2})(\s+.*)?", text[m.end() :].strip())
    if bare is None:
        return None
    n = int(bare[1])
    # Without a price after it, a lone number may itself be the price.
    if PRICE.search(bare[2] or "") or quantity in (n, n * float(m[1])):
        return n
    return None


def count_not_size(
    line: str, quantity: float, unit: str, tracked_unit: str | None
) -> tuple[float, str]:
    """Turn "500G x2 = 1000 g" back into 2 packs. Weight, volume and length are only sizes.

    Items tracked by such a unit stay that way, and so do new products sold by the
    kilogram, because the household keeps rice and flour in kg.
    """
    text = _plain(line)
    sizes = list(SIZE.finditer(text))
    if not sizes or _plain(tracked_unit or "") in MEASURES:
        return quantity, unit
    size = sizes[-1]
    if tracked_unit is None and size[2] in ("kg", "公斤"):
        return quantity, unit

    is_measure = _plain(unit) in MEASURES
    count = find_count(text, size, quantity)
    totals = [(count or 0) * float(s[1]) for s in sizes]  # "30CM 10M" prints two
    if not is_measure and (count is None or quantity not in totals):
        return quantity, unit
    if count is None:
        packs = quantity / float(size[1])
        count = int(packs) if packs >= 1 and packs.is_integer() else 1
    if is_measure:
        unit = "包" if size[2] in WEIGHTS else "支" if size[2] in VOLUMES else "卷"
    return count, tracked_unit or unit


def pack_quantity(
    line: str, quantity: float, unit: str, tracked_unit: str | None
) -> tuple[float, str]:
    """Return (quantity, unit) with the pack size multiplied in.

    tracked_unit is the unit of the existing item, or None for a new product.
    """
    pack = find_pack(line)
    if pack is None or _plain(tracked_unit or unit) in MEASURES:
        return quantity, unit
    text = _plain(line)
    count = find_count(text, _pack_match(text), quantity)

    # Tissues tracked by the box: "100片裝 x2" is 2 boxes, not 200.
    if tracked_unit in CONTAINERS and (pack.loose or pack.unit not in (None, tracked_unit)):
        return (quantity if count is None else count), tracked_unit

    if count is not None:
        total = pack.size * count
    elif quantity % pack.size == 0:
        total = quantity  # the model has most likely multiplied already
    else:
        total = pack.size * quantity

    if tracked_unit is None:
        if pack.unit:
            unit = pack.unit
        elif pack.loose and unit in CONTAINERS:
            unit = "個"
    return total, tracked_unit or unit
