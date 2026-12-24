# 收據辨認 Eval

呢個 folder 用嚟量度「影相 → AI 列出貨品」做得有幾好，同埋改 prompt、換 model 或者換 provider（本地 Ollama 定 Claude）之後係變好定變差。

如果你係第一次整 eval，可以由上至下咁睇。每一節講一個設計決定，同埋點解要咁做。

## 一句講晒

> **Eval ＝ 一堆你人手寫低標準答案嘅例子 ＋ 一個自動打分嘅程式。**
> 改完嘢就成套跑一次，用數字話你知有冇進步，唔再靠「試咗兩張相，好似好咗」。

## 檔案

```
evals/
├── cases/                     # 「黃金標準」（golden set），一個 case 一個 folder
│   ├── 001_corner_shop_receipt/
│   │   ├── image.png          # 張相
│   │   └── expected.json      # 你人手寫嘅標準答案
│   ├── 002_supermarket_english/
│   └── 003_pantry_shelf/
├── holdout/                   # 調 prompt 時未用過嘅收據，格式同 cases 一樣
├── scoring.py                 # 純 Python 打分：唔 call API、有單元測試
├── run_eval.py                # 逐個 case call model（Ollama 或 Claude）→ 打分 → 出報告
├── make_samples.py            # 整 3 張合成示範圖（平時唔使用）
├── make_holdout.py            # 整 holdout 嘅合成收據（平時唔使用）
├── RESULTS-v3.md              # v2 對 v3 嘅結果
├── reports/                   # 揀出嚟公開嘅真跑報告（入 git）
├── private/                   # 你自己嘅真收據（唔入 git，要自己開）
└── results/                   # 每次跑嘅報告（唔入 git）
```

## 設計 1：Golden set ＝ 一張相 ＋ 一份人手答案

`expected.json` 嘅格式：

```json
{
  "description": "呢個 case 想考乜（寫畀將來嘅自己睇）",
  "kind": "receipt",
  "existing_items": [
    {"id": 1, "name": "米", "unit": "kg", "category": "糧油"}
  ],
  "items": [
    {
      "name": "米",
      "aliases": ["泰國香米", "香米"],
      "quantity": 5,
      "unit": "kg",
      "unit_aliases": ["公斤"],
      "matches": "米",
      "optional": false
    }
  ]
}
```

| 欄位 | 意思 |
| --- | --- |
| `kind` | `receipt`（數量＝買咗幾多）或者 `shelf`（數量＝見到幾多） |
| `existing_items` | 影相嗰陣屋企已經有嘅物品。會原封不動交畀 model，等佢學配對 |
| `items[].name` / `aliases` | 呢樣嘢可以接受嘅叫法。model 答中其中一個就算搵到 |
| `quantity` / `unit` / `unit_aliases` | 正確數量同可以接受嘅單位 |
| `matches` | 應該對到邊件已有物品（用名），新嘢就寫 `null` |
| `optional` | 張相本身都睇唔清、點答都得嘅嘢。漏咗唔扣分 |

**點解要人手寫？** 因為「正確」係你屋企嘅習慣：「即食麵 5PK x3」記 3 排定 15 包？呢個 model 自己估唔到，要由你決定，再寫落 label。寫 label 嘅過程本身已經逼你諗清楚規則，而嗰啲規則之後可以搬入 prompt。

**點解要 `existing_items`？** 因為 app 真正需要嘅唔只係「認到米」，而係「知道佢就係你已經有嘅『米』」。每個 case 都固定一份已有清單，成績先可以重現。

## 設計 2：點樣將答案配對

model 寫「JASMINE RICE 8KG」，標準答案寫「米」，算唔算啱？`scoring.py` 分兩輪配對，每件標準答案只可以用一次：

1. **按名**：兩邊都先 normalise（全形轉半形、唔理大細楷、刪空格同標點、刪「8KG」「10卷裝」呢類包裝大細），之後同 `name` 或者任何一個 `aliases` 一樣就算。
2. **按連結**：名唔同，但 model 將佢連去啱嘅已有物品（`matched_item_id`），都算搵到。

配對完：
- model 有、答案冇 ＝ **invented（作出嚟）**，例如將「膠袋」「會員折扣」當貨品
- 答案有、model 冇 ＝ **missed（漏咗）**

刻意唔用「名入面包含」呢類模糊比較。佢會靜靜雞令分數好睇過實際，寧願喺 `aliases` 寫清楚。

**評分器唔會用 app 自己嘅配對程式。** 如果兩邊共用一段有 bug 嘅 code，eval 會同 app 一齊錯，咁就捉唔到 bug。

## 設計 3：度乜嘢

| 指標 | 答緊咩問題 |
| --- | --- |
| **precision** | model 列出嚟嘅嘢，有幾多係真貨品？（低 ＝ 作嘢） |
| **recall** | 張相入面嘅貨品，model 搵到幾多？（低 ＝ 漏嘢） |
| **F1** | 上面兩個嘅綜合分，用嚟一眼比較 |
| quantity correct | 搵到嘅嘢入面，數量啱幾多（相差 0.01 以內） |
| unit correct | 單位啱幾多 |
| linked to right item | 有冇連去啱嘅已有物品（或者啱啱好係新嘢） |
| missed / invented | 實數，報告最尾會逐件列出嚟 |
| est. cost、avg seconds | 平唔平、快唔快。改善質素唔可以唔理成本 |

全部用 **micro-average**：先將所有 case 嘅數加埋，最後先除。所以大張收據嘅比重會大啲。

數量同單位只係計「搵到嘅嘢」。如果 recall 好低，就算數量準確率 100% 都冇意思，所以要一齊睇。

## 設計 4：比較兩個版本

**Provider 介面。** `app/extract.py` 有兩個可以互換嘅 provider：`OllamaProvider`（本地，預設）同 `ClaudeProvider`（有 key 先用）。兩個都：
- 收同樣嘅輸入（張相 ＋ 已有物品清單）
- 用同一套 prompt
- 要求同一個 JSON schema（structured outputs）
- 回同一個 `Extraction`

所以喺 eval 入面換 provider，唯一改變嘅只係 model 本身，比較先公平。將來想試其他本地工具，例如 LM Studio，加多一個有 `available()` 同 `extract()` 嘅 class 就得。

**Prompt 版本。** Prompt 放喺 `app/extract.py` 嘅 `PROMPTS`，每個版本有一個名（`v1`、`v2`…）。**想改 prompt 就加一個新版本，唔好直接改舊嗰個**，咁先可以喺同一套 case 上面比較新舊。

```bash
# 同一個本地 model，兩個 prompt
uv run python -m evals.run_eval --config v1=qwen3-vl:8b-instruct,v1 --config v2=qwen3-vl:8b-instruct,v2

# 細 model 對大 model（大嘅要先 ollama pull）
uv run python -m evals.run_eval --config small=qwen3-vl:8b-instruct --config big=qwen3-vl:32b-instruct

# 本地對 Claude（要 ANTHROPIC_API_KEY；冇 key 就自動跳過 Claude 嗰欄）
uv run python -m evals.run_eval --config local=qwen3-vl:8b-instruct --config claude=claude-opus-5-5
```

`--config` 嘅格式係 `名=model[,prompt[,effort]]`：
- model 以 `claude` 開頭就用 Claude，其他一律當係 Ollama model 名
- `effort` 只係 Claude 先有
- 冇寫嘅部分就用 app 嘅預設值
- 未準備好嘅 provider（Ollama 冇開、未 pull、冇 key）會跳過，並話你知點解

報告會將每個版本排成一欄，再逐個 case 比較，連成本（本地係 $0）同每張相用幾多秒都有。本地 model 免費但慢，Claude 要錢但快，eval 會將兩樣擺埋一齊畀你揀。

`v1` 係最簡單嘅 baseline，`v2` 加咗更明確嘅規則，例如包裝數量要相乘、唔好列總數同膠袋。`v2` 喺第一份有紀錄嘅真跑報告之前已經寫好，所以佢唔係根據嗰份報告嘅錯處改出嚟。

**v2 嘅分數有水份。** 佢嘅例子「廁紙 10卷裝 x2」同「JASMINE RICE 8KG」同 case 001、002 嘅內容重疊，即係 prompt 已經見過部分測試題。所以數量準確率由 77% 升到 92%，唔可以當係真進步。報告喺 [reports/2026-12-20-qwen3-vl-8b-v1-v2.md](reports/2026-12-20-qwen3-vl-8b-v1-v2.md)。

**App 而家預設用 `v3`。** 佢換走咗同 case 重疊嘅例子，並用 `holdout/` 嘅收據測過：數量比 v2 準，但單位差咗。結果同取捨睇 [RESULTS-v3.md](RESULTS-v3.md)。

之後改 prompt 就應該跟「跑 → 睇錯處 → 改 → 用未見過嘅 case 再跑」呢個循環，咁先係 eval 最大嘅用處。

## 設計 5：唔使錢都試到

| 指令 | 用途 |
| --- | --- |
| `--dry-run` | 唔 call 任何 model，扮一個「大致啱但有錯」嘅 model（漏一樣、錯一個數、作一樣），等你睇吓報告長咩樣 |
| `--rescore 某次/predictions.json` | 用上次 model 嘅答案重新打分。改咗 label 或者評分規則就用呢個，唔使再等 model 或者俾錢 |
| `--only 001` | 淨係跑名入面有 `001` 嘅 case |

每次真跑都會將 model 嘅原始答案儲落 `predictions.json`，報告就喺 `report.md`。

## 開始用

```bash
uv run python -m evals.run_eval --dry-run        # 唔使任何 model，睇吓報告
brew install ollama && brew services start ollama
ollama pull qwen3-vl:8b-instruct                 # 大約 6 GB
uv run python -m evals.run_eval                  # 用本地 model 真跑
```

本地 model 第一次跑要將 model load 入記憶體，會慢啲；之後每張相大約十幾秒至一分鐘，視乎部機。

## 加你自己嘅真收據

3 張示範圖係電腦畫出嚟嘅，太乾淨，分數會好過現實。**真正有用嘅係你自己嘅相。**

1. 開一個新 folder，例如 `evals/private/010_wellcome_dec/`。用數字開頭會比較易排序。`evals/private/` 唔會入 git。
2. 將相放入去，改名做 `image.jpg`（或者 `.png`、`.webp`）。最好用手機影，唔好太細，5 MB 以內。
3. 抄一份示範嘅 `expected.json` 過嚟改：
   - `existing_items`：寫低當時屋企有咩，`id` 求其但唔好重複就得
   - `items`：張相入面**每一樣**貨品都要寫，唔好淨係寫 model 認到嘅
   - 諗多幾個 `aliases`：英文名、簡稱、收據上嘅縮寫
   - 真係點答都得嘅就加 `"optional": true`
4. 跑 `uv run python -m evals.run_eval --cases evals/private --dry-run`，check 吓 label 讀唔讀到。
5. 跑 `uv run python -m evals.run_eval --cases evals/private`，打開 `report.md` 睇 Details。

**實用貼士：**
- **先求多樣，再求多。** 唔同舖頭、中英文、皺咗嘅、影斜咗嘅、手寫單、雪櫃相。10 至 20 個唔同類型嘅 case，好過 50 張同一間超市嘅單。
- **model 錯咗，未必係 model 錯。** 睇 Details 嗰陣，先問自己 label 係咪寫錯或者寫得唔清楚。改咗 label 就用 `--rescore`。
- **唔好用同一批 case 嚟改 prompt 又嚟報成績。** case 多咗之後，留幾個唔好睇住嚟改 prompt，最後先用佢哋 check 吓係咪真係進步咗，定只係啱晒呢幾張相。
- **私隱：** 收據可能有會員號碼、信用卡尾數同地址。真收據放 `evals/private/`，唔好放 `evals/cases/`，因為後者會入 git。想公開某張，就要先遮晒呢啲資料。
