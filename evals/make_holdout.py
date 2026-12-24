"""Render the held-out receipts in evals/holdout*/ from HTML.

The labels in their expected.json files were written by hand from the text
below, before any model saw the images. Don't tune a prompt on these: once you
have, they are ordinary cases and you need new held-out ones.

holdout2 was added for app/receipt_rules.py, because the mistakes on holdout were
already known when those rules were written. holdout3 was added the same way for
the rule that stops weights being read as quantities, and holdout4 for
linking: most of its products are new, next to existing items of a similar kind.
holdout5 is for lengths read as quantities.

    uv run --with playwright python -m evals.make_holdout holdout5
"""

import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright

from evals.make_samples import RECEIPT_CSS

EVALS = Path(__file__).parent


def receipt(
    shop: str, sub: str, lines: list[tuple[str, str, str]], footer: list[tuple[str, str]]
) -> str:
    body = "".join(
        f'<tr><td>{name}</td><td class="n">{count}</td><td class="n">{price}</td></tr>'
        for name, count, price in lines
    )
    foot = "".join(f'<tr><td>{name}</td><td class="n">{price}</td></tr>' for name, price in footer)
    return (
        f'<style>{RECEIPT_CSS}</style><div class="r"><h1>{shop}</h1><div class="c">{sub}</div><hr>'
        f"<table>{body}</table><hr><table>{foot}</table></div>"
    )


SAMPLES = {
    "holdout": {
        "h01_drugstore_chinese": receipt(
            "康健藥房",
            "沙田 示範道 21 號<br>2026-12-19 13:20",
            [
                ("牙膏 2支裝", "x3", "87.00"),
                ("洗頭水 750ML", "x1", "49.90"),
                ("紙巾 6包裝", "x2", "39.80"),
                ("口罩 30個裝", "x1", "45.00"),
                ("購物袋", "x1", "1.00"),
                ("會員9折", "", "-22.20"),
            ],
            [("總數", "200.50"), ("現金", "210.00"), ("找續", "9.50")],
        ),
        "h02_supermarket_english": receipt(
            "HARBOUR GROCER",
            "DEMO BRANCH 07<br>20/12/2026 18:31",
            [
                ("ORANGE JUICE 1L", "2", "43.80"),
                ("TUNA CHUNKS 4PK", "2", "79.80"),
                ("SPAGHETTI 500G", "3", "38.70"),
                ("OLIVE OIL 750ML", "1", "89.90"),
                ("COFFEE CAPSULE 10PC", "4", "156.00"),
                ("CARRIER BAG", "1", "1.00"),
                ("&nbsp;&nbsp;MEMBER DISC", "", "-12.00"),
            ],
            [("SUBTOTAL", "397.20"), ("MASTERCARD", "397.20")],
        ),
        "h03_household_mixed": receipt(
            "好家庭日用",
            "觀塘 示範里 3 號<br>2026-12-20 11:05",
            [
                ("啤酒 330ML 6罐裝", "x2", "118.00"),
                ("蠔油 510G", "x2", "45.80"),
                ("砂糖 1KG", "x2", "27.00"),
                ("LED燈泡 2個裝", "x3", "105.00"),
                ("垃圾袋 30個裝", "x2", "39.80"),
                ("購物袋徵費", "x1", "1.00"),
                ("優惠券", "", "-15.00"),
            ],
            [("合計", "321.60"), ("轉數快", "321.60")],
        ),
    },
    "holdout2": {
        "h04_wholesale_chinese": receipt(
            "大眾批發",
            "荃灣 示範街 55 號<br>2026-12-22 17:48",
            [
                ("濕紙巾 80片 3包裝", "x2", "59.80"),
                ("梳打水 330ML 8罐裝", "x2", "76.00"),
                ("豆奶 250ML 6包裝", "x4", "88.00"),
                ("紙杯 50隻裝", "x1", "22.90"),
                ("&nbsp;&nbsp;第2件半價", "", "-11.00"),
                ("環保購物袋", "x1", "5.00"),
            ],
            [("總數", "240.70"), ("八達通", "240.70")],
        ),
        "h05_convenience_english": receipt(
            "PEAK EXPRESS",
            "DEMO OUTLET 31<br>23/12/2026 08:12",
            [
                ("TEA BAG 25PC", "2", "51.80"),
                ("KITCHEN SPONGE 3PK", "2", "31.80"),
                ("RAZOR 2'S", "2", "65.80"),
                ("BLEACH 1.5L", "1", "19.90"),
                ("CORN FLAKES 500G", "2", "73.80"),
                ("PLASTIC BAG", "1", "1.00"),
            ],
            [("TOTAL", "244.10"), ("CASH", "300.00"), ("CHANGE", "55.90")],
        ),
        "h06_frozen_mixed": receipt(
            "鮮凍小廚",
            "元朗 示範徑 9 號<br>2026-12-23 20:30",
            [
                ("雪糕 2杯裝", "x2", "49.80"),
                ("保鮮袋 100個裝", "x1", "18.90"),
                ("米粉 400G", "x3", "35.70"),
                ("廚房紙 4卷裝", "x3", "83.70"),
                ("DUMPLING 12PCS", "x3", "95.70"),
                ("膠袋收費", "x2", "2.00"),
            ],
            [("合計", "285.80"), ("信用卡", "285.80")],
        ),
    },
    "holdout3": {
        "h07_grocer_english": receipt(
            "SUNRISE FOODS",
            "DEMO STORE 08<br>24/12/2026 11:26",
            [
                ("ROLLED OATS 800G", "2", "59.80"),
                ("CHEDDAR CHEESE 250G", "3", "98.70"),
                ("TOMATO KETCHUP 570G", "1", "23.90"),
                ("COCONUT WATER 330ML", "4", "51.60"),
                ("BROWN SUGAR 454G", "2", "25.80"),
                ("SHOPPING BAG", "1", "1.00"),
            ],
            [("TOTAL", "260.80"), ("OCTOPUS", "260.80")],
        ),
        "h08_market_chinese": receipt(
            "豐盛糧油",
            "屯門 示範坊 12 號<br>2026-12-24 09:15",
            [
                ("粉絲 200G", "x4", "38.00"),
                ("冬菇 150G", "x2", "96.00"),
                ("糙米 3KG", "x2", "89.80"),
                ("醋 600ML", "x2", "27.80"),
                ("紫菜 50G 3包裝", "x2", "45.60"),
                ("膠袋", "x1", "1.00"),
            ],
            [("總數", "298.20"), ("現金", "300.00"), ("找續", "1.80")],
        ),
        "h09_snacks_mixed": receipt(
            "零食站",
            "旺角 示範道 77 號<br>2026-12-24 14:02",
            [
                ("薯片 170G", "x3", "50.70"),
                ("朱古力 100G", "x5", "79.50"),
                ("HONEY 500G", "x1", "46.90"),
                ("洗衣液 3L", "x2", "119.80"),
                ("果仁 30G 10包裝", "x2", "99.80"),
                ("會員折扣", "", "-20.00"),
            ],
            [("合計", "376.70"), ("信用卡", "376.70")],
        ),
    },
    "holdout4": {
        "h10_dry_goods_chinese": receipt(
            "德記雜貨",
            "深水埗 示範街 40 號<br>2026-12-24 16:20",
            [
                ("腐竹 180G", "x2", "36.00"),
                ("紅豆 400G", "x1", "15.80"),
                ("麻油 200ML", "x1", "28.90"),
                ("八角 50G", "x1", "12.00"),
                ("海鹽 500G", "x2", "19.80"),
                ("購物袋", "x1", "1.00"),
            ],
            [("總數", "113.50"), ("八達通", "113.50")],
        ),
        "h11_deli_english": receipt(
            "CORNER DELI",
            "DEMO ROAD 19<br>24/12/2026 17:05",
            [
                ("BUTTER 227G", "2", "71.80"),
                ("STRAWBERRY JAM 340G", "1", "32.90"),
                ("SAUSAGE 8PC", "2", "63.80"),
                ("BLACK PEPPER 45G", "1", "21.50"),
                ("FROZEN PEAS 1KG", "1", "24.90"),
                ("CARRIER BAG", "1", "1.00"),
            ],
            [("TOTAL", "215.90"), ("VISA", "215.90")],
        ),
        "h12_home_mixed": receipt(
            "家居百貨",
            "將軍澳 示範徑 6 號<br>2026-12-24 18:44",
            [
                ("錫紙 10M", "x1", "18.90"),
                ("蚊香 10片裝", "x2", "35.80"),
                ("牙線 50M", "x3", "56.70"),
                ("HAND SOAP 250ML", "x2", "39.80"),
                ("衣架 5個裝", "x2", "29.80"),
                ("會員折扣", "", "-10.00"),
            ],
            [("合計", "171.00"), ("轉數快", "171.00")],
        ),
    },
    "holdout5": {
        "h13_hardware_chinese": receipt(
            "明記五金",
            "葵涌 示範街 17 號<br>2026-12-24 12:10",
            [
                ("雙面膠紙 2CM 10M", "x2", "25.80"),
                ("牛油紙 5M", "x3", "44.70"),
                ("拖板 3M", "x1", "79.00"),
                ("竹籤 20CM 100支裝", "x2", "19.80"),
                ("繃帶 4.5M", "x4", "39.60"),
                ("膠袋", "x1", "1.00"),
            ],
            [("總數", "209.90"), ("現金", "210.00"), ("找續", "0.10")],
        ),
        "h14_homeware_english": receipt(
            "HOME BASICS",
            "DEMO MALL 212<br>24/12/2026 13:37",
            [
                ("CLING FILM 30M", "2", "39.80"),
                ("RIBBON 25M", "1", "14.90"),
                ("GARDEN HOSE 15M", "1", "128.00"),
                ("CANDLE 20CM", "6", "59.40"),
                ("STRING 50M", "2", "23.80"),
                ("PLASTIC BAG", "1", "1.00"),
            ],
            [("TOTAL", "266.90"), ("MASTERCARD", "266.90")],
        ),
        "h15_craft_mixed": receipt(
            "手作小店",
            "太子 示範道 63 號<br>2026-12-24 15:55",
            [
                ("毛冷 100M", "x5", "95.00"),
                ("魔術貼 1M", "x3", "36.00"),
                ("魚絲 100M 2卷裝", "x2", "48.00"),
                ("GLUE 60ML", "x2", "31.80"),
                ("橡筋 100G", "x1", "12.90"),
                ("購物袋徵費", "x1", "1.00"),
            ],
            [("合計", "224.70"), ("八達通", "224.70")],
        ),
    },
}


async def main(folder: str) -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        page = await browser.new_page(device_scale_factor=2)
        for name, html in SAMPLES[folder].items():
            out = EVALS / folder / name
            out.mkdir(parents=True, exist_ok=True)
            await page.set_content(f'<meta charset="utf-8">{html}')
            await page.locator(".r").screenshot(path=str(out / "image.png"))
            print("wrote", out / "image.png")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "holdout"))
