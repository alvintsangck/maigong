"""Render the synthetic sample cases in evals/cases/ from HTML.

Only needed if you want to change the samples. Uses Playwright with your
installed Google Chrome:

    uv run --with playwright python evals/make_samples.py

The shops and receipts are made up. Real receipts should be photos you take.
"""

import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

CASES = Path(__file__).parent / "cases"

RECEIPT_CSS = """
body { margin: 0; background: #d9d4cc; display: flex; justify-content: center; align-items: flex-start; padding: 24px; }
.r { width: 300px; background: #fffdf8; padding: 18px 16px 26px; box-shadow: 0 2px 8px #0003;
     font: 14px/1.5 "Courier New", "PingFang HK", monospace; color: #222; transform: rotate(-1.2deg); }
h1 { font-size: 18px; text-align: center; margin: 0; } .c { text-align: center; font-size: 12px; }
table { width: 100%; border-collapse: collapse; margin: 8px 0; } td.n { text-align: right; }
hr { border: 0; border-top: 1px dashed #777; }
"""

SAMPLES = {
    "001_corner_shop_receipt": f"""
<style>{RECEIPT_CSS}</style><div class="r">
<h1>街坊士多</h1><div class="c">大埔墟 示範街 8 號<br>2026-12-18 19:42  機號 02</div><hr>
<table>
<tr><td>泰國香米 5KG</td><td class="n">x1</td><td class="n">78.00</td></tr>
<tr><td>廁紙 10卷裝</td><td class="n">x2</td><td class="n">96.00</td></tr>
<tr><td>雞蛋 12隻裝</td><td class="n">x1</td><td class="n">32.50</td></tr>
<tr><td>生抽 500ML</td><td class="n">x1</td><td class="n">18.90</td></tr>
<tr><td>鮮奶 1L</td><td class="n">x2</td><td class="n">47.00</td></tr>
<tr><td>膠袋</td><td class="n">x1</td><td class="n">1.00</td></tr>
</table><hr>
<table><tr><td>小計</td><td class="n">273.40</td></tr><tr><td>會員折扣</td><td class="n">-10.00</td></tr>
<tr><td><b>總數</b></td><td class="n"><b>263.40</b></td></tr><tr><td>八達通</td><td class="n">263.40</td></tr></table>
<div class="c">多謝惠顧</div></div>""",
    "002_supermarket_english": f"""
<style>{RECEIPT_CSS}</style><div class="r">
<h1>HAPPY VALLEY FRESH MART</h1><div class="c">DEMO STORE #114<br>18/12/2026 10:05</div><hr>
<table>
<tr><td>JASMINE RICE 8KG</td><td class="n">1</td><td class="n">96.00</td></tr>
<tr><td>FREE RANGE EGGS 10PC</td><td class="n">2</td><td class="n">58.00</td></tr>
<tr><td>DISHWASH LIQ 1L</td><td class="n">1</td><td class="n">24.90</td></tr>
<tr><td>INSTANT NOODLE 5PK</td><td class="n">3</td><td class="n">45.00</td></tr>
<tr><td>&nbsp;&nbsp;PROMO 3 FOR 40</td><td class="n"></td><td class="n">-5.00</td></tr>
</table><hr>
<table><tr><td>TOTAL</td><td class="n">218.90</td></tr><tr><td>VISA ****</td><td class="n">218.90</td></tr>
<tr><td>POINTS EARNED</td><td class="n">218</td></tr></table>
<div class="c">THANK YOU</div></div>""",
    "003_pantry_shelf": """
<style>
body { margin: 0; background: #efe6d8; padding: 20px; font: 600 15px "PingFang HK", sans-serif; }
.shelf { width: 820px; background: #a8784a; padding: 14px 16px 0; border-radius: 6px; }
.row { display: flex; gap: 14px; align-items: flex-end; padding: 10px 6px; border-bottom: 14px solid #6e4b2a; min-height: 110px; }
.thing { display: flex; flex-direction: column; align-items: center; font-size: 11px; color: #fff; }
.e { font-size: 52px; line-height: 1; }
.can { width: 46px; height: 62px; background: linear-gradient(90deg,#b8bcc2,#eef0f2,#9aa0a6); border-radius: 6px;
       display: flex; align-items: center; justify-content: center; color: #a3121b; font-size: 11px; text-align: center; }
.bottle { width: 30px; height: 90px; background: #3b1e0e; border-radius: 10px 10px 4px 4px; color: #f4d58d;
          writing-mode: vertical-rl; display: flex; align-items: center; justify-content: center; font-size: 12px; }
</style>
<div class="shelf">
 <div class="row">
  <div class="thing"><div class="can">午餐肉</div></div>
  <div class="thing"><div class="can">午餐肉</div></div>
  <div class="thing"><div class="can">午餐肉</div></div>
  <div class="thing"><div class="bottle">生抽</div></div>
  <div class="thing"><div class="bottle">生抽</div></div>
 </div>
 <div class="row">
  <div class="thing"><span class="e">🧻</span></div>
  <div class="thing"><span class="e">🧻</span></div>
  <div class="thing"><span class="e">🧻</span></div>
  <div class="thing"><span class="e">🧻</span></div>
  <div class="thing"><span class="e">🥚</span></div>
  <div class="thing"><span class="e">🥚</span></div>
  <div class="thing"><span class="e">🥚</span></div>
  <div class="thing"><span class="e">🥚</span></div>
  <div class="thing"><span class="e">🥚</span></div>
  <div class="thing"><span class="e">🥚</span></div>
 </div>
</div>""",
}


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        page = await browser.new_page(device_scale_factor=2)
        for name, html in SAMPLES.items():
            out = CASES / name
            out.mkdir(parents=True, exist_ok=True)
            await page.set_content(f'<meta charset="utf-8">{html}')
            target = page.locator(".r, .shelf").first
            await target.screenshot(path=str(out / "image.png"))
            print("wrote", out / "image.png")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
