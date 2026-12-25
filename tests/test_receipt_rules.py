import pytest

from app.extract import ExtractedItem, Extraction, clean_up
from app.receipt_rules import count_not_size, is_carrier_bag, pack_quantity


@pytest.mark.parametrize(
    "line",
    [
        "膠袋",
        "膠袋 x1 1.00",
        "購物袋徵費",
        "環保購物袋 x2",
        "大膠袋 1個",
        "膠袋 2個",
        "CARRIER BAG 1 1.00",
        "Plastic Bag",
        "PLASTIC SHOPPING BAG x1",
        "BAG LEVY 1.00",
    ],
)
def test_carrier_bags_are_recognised(line):
    assert is_carrier_bag(line)


@pytest.mark.parametrize(
    "line",
    [
        "垃圾膠袋 x2",
        "垃圾袋 30個裝 x2",
        "保鮮袋 x1",
        "密實袋",
        "茶包 x1",
        "膠袋 100個裝 x1",
        "GARBAGE BAG 1",
        "TEA BAG 25PC",
        "FREEZER BAGS",
        "PLASTIC BAG 100PCS",
        "",
    ],
)
def test_bags_you_buy_to_use_are_kept(line):
    assert not is_carrier_bag(line)


@pytest.mark.parametrize(
    "line, quantity, unit, tracked, expected",
    [
        # the model gave the number of packs
        ("乳酪 4杯裝 x3", 3, "杯", None, (12, "杯")),
        ("YOGURT 4PK 3 45.00", 3, "杯", None, (12, "杯")),
        ("YOGURT 4PK", 3, "杯", None, (12, "杯")),
        # it had multiplied already
        ("乳酪 4杯裝 x3", 12, "杯", None, (12, "杯")),
        ("YOGURT 4PK", 12, "杯", None, (12, "杯")),
        # it gave something else
        ("乳酪 4杯裝 x3", 7, "杯", None, (12, "杯")),
        # same pack size and count
        ("電芯 2粒裝 x2", 2, "粒", None, (4, "粒")),
        ("YOGURT 2PK 2", 2, "杯", None, (4, "杯")),
        # one pack, and a price that is not a count
        ("棉花棒 200支裝", 1, "盒", None, (200, "支")),
        ("棉花棒 200支裝 15", 1, "盒", None, (200, "支")),
        ("BATTERY 8PC 2", 2, "包", None, (16, "個")),
        ("RAZOR 5'S x2", 2, "個", None, (10, "個")),
        # the apostrophe is often left out
        ("OMEGA 3 EGGS L BRN 18S", 1, "隻", "隻", (18, "隻")),
        ("OMEGA 3 EGGS L BRN 18S 2 9.98", 2, "隻", "隻", (36, "隻")),
        ("CHARGER X5S", 1, "個", None, (1, "個")),
        # the existing item's unit wins
        ("電芯 8個裝 x2", 2, "排", "粒", (16, "粒")),
        ("濕紙巾 80片裝 x2", 160, "片", "包", (2, "包")),
        ("濕紙巾 80片 3包裝 x2", 2, "包", "包", (6, "包")),
        ("茶 25包裝 x2", 50, "包", "盒", (2, "盒")),
        ("FLOUR 1KG 2PK x3", 6, "kg", "kg", (6, "kg")),
        # an offer is not a pack
        ("薯片 第2件半價 x2", 2, "包", None, (2, "包")),
        # sizes are not pack sizes
        ("汽水 1.25L x2", 2, "支", None, (2, "支")),
        ("FLOUR 2KG 3", 6, "kg", None, (6, "kg")),
        ("CRACKERS 500G 2", 2, "包", None, (2, "包")),
    ],
)
def test_pack_quantity(line, quantity, unit, tracked, expected):
    assert pack_quantity(line, quantity, unit, tracked) == expected


@pytest.mark.parametrize(
    "line, quantity, unit, tracked, expected",
    [
        ("CRACKERS 200G 3 45.00", 600, "g", None, (3, "包")),
        ("餅乾 200克 x3", 600, "克", None, (3, "包")),
        ("果汁 1.5L x2", 3, "公升", None, (2, "支")),
        ("CRACKERS 200G", 600, "g", None, (3, "包")),
        ("CRACKERS 200G", 200, "g", None, (1, "包")),
        ("CRACKERS 200G 3 45.00", 0.6, "kg", None, (3, "包")),
        # weight with a plausible unit
        ("餅乾 200G x3", 600, "盒", None, (3, "盒")),
        # the existing item's unit wins
        ("餅乾 200G x3", 600, "克", "盒", (3, "盒")),
        ("糙米 2KG x3", 6, "kg", "包", (3, "包")),
        ("糙米 2KG x3", 6, "kg", "kg", (6, "kg")),
        ("即溶粉 500G x2", 1000, "g", "g", (1000, "g")),
        # new products sold by the kilogram
        ("糙米 2KG x3", 6, "kg", None, (6, "kg")),
        # lengths
        ("繩 20M x3", 60, "卷", None, (3, "卷")),
        ("繩 20M x3", 60, "米", None, (3, "卷")),
        ("ROPE 20M 1 15.00", 20, "卷", None, (1, "卷")),
        ("膠紙 5CM 20M x2", 40, "個", None, (2, "個")),
        ("膠紙 20M x 5CM x2", 40, "個", None, (2, "個")),
        ("布 3碼 x2", 6, "碼", "碼", (6, "碼")),
        # already right, or no size printed
        ("果汁 1L x2", 2, "盒", None, (2, "盒")),
        ("果汁 1L 6包裝 x2", 12, "包", None, (12, "包")),
        ("蘋果 x3", 3, "個", None, (3, "個")),
    ],
)
def test_count_not_size(line, quantity, unit, tracked, expected):
    assert count_not_size(line, quantity, unit, tracked) == expected


def test_weight_and_pack_size_on_one_line():
    item = ExtractedItem(
        name="果汁",
        quantity=3000,
        unit="ml",
        matched_item_id=None,
        source_text="果汁 250ML 6包裝 x2",
    )
    (result,) = clean_up(Extraction(items=[item]), [], "receipt").items
    assert (result.quantity, result.unit) == (12, "包")


def answer():
    return Extraction(
        items=[
            ExtractedItem(
                name="電芯", quantity=2, unit="粒", matched_item_id=1, source_text="電芯 8粒裝 x2"
            ),
            ExtractedItem(
                name="膠袋", quantity=1, unit="個", matched_item_id=None, source_text="膠袋 x1"
            ),
        ]
    )


def test_clean_up_applies_to_receipts_only():
    existing = [{"id": 1, "name": "電芯", "unit": "粒"}]
    assert [(i.name, i.quantity) for i in clean_up(answer(), existing, "receipt").items] == [
        ("電芯", 16)
    ]
    assert [i.quantity for i in clean_up(answer(), existing, "shelf").items] == [2, 1]
