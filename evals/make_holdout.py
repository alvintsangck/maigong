"""Render the held-out receipts in evals/holdout/ from HTML.

The labels in evals/holdout/*/expected.json were written by hand from the text
below, before any model saw the images. Don't tune a prompt on these: once you
have, they are ordinary cases and you need new held-out ones.

    uv run --with playwright python -m evals.make_holdout
"""

import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

from evals.make_samples import RECEIPT_CSS

HOLDOUT = Path(__file__).parent / "holdout"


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
}


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        page = await browser.new_page(device_scale_factor=2)
        for name, html in SAMPLES.items():
            out = HOLDOUT / name
            out.mkdir(parents=True, exist_ok=True)
            await page.set_content(f'<meta charset="utf-8">{html}')
            await page.locator(".r").screenshot(path=str(out / "image.png"))
            print("wrote", out / "image.png")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
