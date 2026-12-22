# 米缸 MaiGong

> **In short:** MaiGong ("rice jar") is a home inventory app for a Hong Kong household. It tracks what is in stock, warns when something is running low, and reads receipt or shelf photos with a vision model. The model runs locally through Ollama by default, with Claude as an optional provider. You review every proposed change before stock is updated. Built with FastAPI, SQLModel, SQLite and a mobile PWA, with a small eval harness for comparing prompts and models.

屋企存貨 app：米缸就嚟見底嗰陣，提你要補貨；影張收據，AI 幫你入貨。

- [架構](#架構)
- [Eval 結果](#結果)
- [限制](#限制)

## 架構

```mermaid
flowchart LR
    PWA["手機 PWA<br>app/static/"] -->|HTTP / JSON| API["FastAPI<br>app/main.py"]
    API -->|SQLModel| DB[("SQLite")]
    API -->|相 + 已有物品| EX["讀相 provider<br>app/extract.py"]
    EX -->|預設| OLL["本機 Ollama<br>qwen3-vl:8b-instruct"]
    EX -.->|可選| CL["Claude API"]
    EVAL["Eval runner<br>evals/run_eval.py"] --> EX
    EVAL --> SCORE["評分<br>evals/scoring.py"]
```

影相入貨嘅流程：

1. PWA 將張相傳去 `POST /receipts/scan`。相只會喺記憶體處理，app 唔會儲低。
2. `app/extract.py` 將張相同已有物品清單交畀 model，要求佢跟固定 JSON schema 回答，再用 Pydantic 驗證。Model 作出嚟嘅物品 id 會被清走。
3. API 只係回傳建議改動，**唔會改存貨**。
4. 你檢查、修改同確認之後，`POST /receipts/apply` 先會喺同一個 transaction 入面更新存貨同出入記錄。

`app/extract.py` 唔依賴 FastAPI 或者資料庫，所以 app 同 eval 行嘅係同一段讀相 code。評分就刻意同 app 嘅配對邏輯分開，避免兩邊一齊錯。

## 安裝同起動

```bash
brew install uv          # 未有 uv 先要裝
uv sync                  # 裝好 Python 同所有依賴
uv run uvicorn app.main:app --reload
```

起咗之後：

- <http://127.0.0.1:8000/> 係手機版介面（PWA）
- <http://127.0.0.1:8000/docs> 可以喺瀏覽器度試晒啲 API

預設資料庫係 `./inventory.db`（SQLite），想用第個就設 `DATABASE_URL` 環境變數。

## 手機介面（PWA）

FastAPI 直接出 `app/static/` 入面嘅檔，唔使另外 build。功能：

- 物品按類別分組，就快用晒嘅會喺最頂用橙色標住
- 每樣嘢有 −／＋ 掣，一㩒就記低「用咗」或者「買咗」
- 「＋ 加嘢」加新物品；㩒物品個名就睇到出入記錄，亦可以喺度刪除

**加落手機主畫面**：用手機瀏覽器打開個網址，iPhone 用 Safari 嘅「分享 → 加至主畫面」，Android Chrome 用選單入面嘅「安裝應用程式」。

注意：service worker 只會喺 `localhost` 或者 HTTPS 下運作。所以喺屋企 Wi-Fi 用 `http://192.168.x.x:8000` 打開，都可以加落主畫面，但唔會有離線 cache。要完整 PWA 就要部署去有 HTTPS 嘅地方（睇下面）。喺同一個 Wi-Fi 用手機開，記得用 `--host 0.0.0.0` 起 server。

Icon 係 `scripts/make_icons.py` 用純 Python 畫出嚟嘅，想改就改完再跑：

```bash
uv run python scripts/make_icons.py
```

## 影相入貨（本地 AI 睇收據）

㩒介面右上角「📷 影相」，揀「收據」或者「櫃桶」再影相：

- **收據**：AI 列出買咗咩，數量會**加**落存貨
- **櫃桶**：AI 數吓見到幾多，存貨會**改做**呢個數

AI 會估每樣嘢係唔係你已經有嘅物品。你可以喺清單度改數量、改配對、剔走唔要嘅，㩒「套用」先會真正改存貨，每一筆都會入出入記錄。

### 用邊個 model 睇相

讀相嗰部分可以換 provider（`app/extract.py`），用環境變數揀：

| Provider | 幾時用 | 設定 |
| --- | --- | --- |
| **Ollama**（預設） | 本地 vision model，免費，張相唔會離開部機 | `OLLAMA_MODEL`（預設 `qwen3-vl:8b-instruct`）、`OLLAMA_HOST`（預設 `http://localhost:11434`） |
| Claude（可選） | 有 Anthropic API key 先用 | `EXTRACTOR_PROVIDER=claude`、`ANTHROPIC_API_KEY`、`CLAUDE_MODEL`（預設 `claude-opus-5-5`） |

**第一次用 Ollama：**

```bash
brew install ollama
brew services start ollama          # 或者 ollama serve
ollama pull qwen3-vl:8b-instruct    # 大約 6 GB
uv run uvicorn app.main:app --reload
```

如果 provider 未準備好（Ollama 冇開、未 pull model、用 Claude 但冇 key），掃描 endpoint 會回 503，並講你知要做乜，其他功能照用。API key 唔會寫入 code，亦唔會印出嚟。

用 Docker 跑嘅話，container 入面要連返部 Mac 嘅 Ollama：加 `-e OLLAMA_HOST=http://host.docker.internal:11434`。

兩個 provider 用同一套 prompt（預設 `v3`）同同一個 JSON 格式，所以可以用 eval 公平比較。用 Claude 嗰陣，如果安全機制拒絕咗張相，API 會自動用另一個合適嘅 model 再試（server-side fallback）。

## Eval：量度 AI 睇得準唔準

`evals/` 有一套標準答案（每個 case 一張相加一份人手寫嘅 JSON），同埋一個自動打分嘅 runner。可以比較唔同 prompt、唔同本地 model，或者本地對 Claude。詳細設計同點樣加你自己嘅收據，睇 [evals/README.md](evals/README.md)。

```bash
uv run python -m evals.run_eval --dry-run    # 唔使任何 model，睇吓報告長咩樣
uv run python -m evals.run_eval              # 用預設本地 model 真跑
uv run python -m evals.run_eval --config v2=qwen3-vl:8b-instruct,v2 --config v3=qwen3-vl:8b-instruct,v3
```

### 結果

App 預設用 prompt `v3`。2026-12-21 用本機 `qwen3-vl:8b-instruct` 跑 3 張調 prompt 時未用過嘅合成收據（held-out，共 14 件貨品）：

| 指標 | prompt v2 | prompt v3 |
| --- | --- | --- |
| 數量啱 | 50%（7/14） | 71%（10/14） |
| 單位啱 | 86%（12/14） | 79%（11/14） |

F1、precision 同 recall 兩版都係 100%。**v3 嘅單位準確度退步咗**，轉用佢係取捨：數量錯嘅影響大過單位用字錯。每套圖只有 13 至 14 件貨品，錯一件就差約 7 個百分點，所以只可以當方向參考。原有 3 張圖嘅 v2 對 v3 結果同逐個錯處：[evals/RESULTS-v3.md](evals/RESULTS-v3.md)

#### 較早嘅 v1 對 v2

2026-12-20 用本機 `qwen3-vl:8b-instruct` 跑，3 張圖，共 13 件貨品：

| 指標 | prompt v1 | prompt v2 |
| --- | --- | --- |
| F1 | 96% | 96% |
| Precision | 93% | 93% |
| Recall | 100% | 100% |
| 數量啱 | 77%（10/13） | 92%（12/13） |

完整報告（包括逐個錯處）：[evals/reports/2026-12-20-qwen3-vl-8b-v1-v2.md](evals/reports/2026-12-20-qwen3-vl-8b-v1-v2.md)

**睇呢啲數字要留意：**

- **全部都係電腦畫嘅合成圖**，唔係真相。樣本好細，圖又乾淨，唔代表真收據嘅表現。
- **77% 升到 92% 唔可以當係真進步。** v2 prompt 入面嘅例子（「廁紙 10卷裝 x2」同「JASMINE RICE 8KG」）同測試收據嘅內容重疊。v2 只係比 v1 多啱 2 件貨品嘅數量，其中一件就係廁紙。v3 已經換走重疊嘅例子，並用上面嘅 held-out 收據測試。

## 限制

- **未有登入保護。** 任何開到個網址嘅人都可以睇同改存貨，所以唔好直接部署上公開網絡。
- **未用真收據測試過。** 目前嘅 eval 只有 6 張合成圖（3 張原有、3 張 held-out）。
- **膠袋會被當成貨品。** v2 同 v3 prompt 都叫 model 唔好列，但原有 case 嗰行「膠袋」佢照列。
- **包裝數量會計錯。** v3 改善咗但未解決，例如 held-out 嘅吞拿魚 4 罐裝 x2，標準答案係 8 罐，佢答 2 罐。

所以掃描結果一定要人手確認先會入存貨。

## 跑測試

```bash
uv run pytest -q
```

測試入面 call model 嘅部分全部係假嘅，所以唔使裝 Ollama，亦唔使 API key。

## 加新依賴

```bash
uv add 套件名            # 正式依賴
uv add --dev 套件名      # 只係開發用
```

## 用 Docker 跑

```bash
docker build -t maigong .
docker run -d --name maigong -p 8000:8000 -v maigong-data:/data maigong
```

SQLite 檔喺 container 入面嘅 `/data/inventory.db`（`DATABASE_URL=sqlite:////data/inventory.db`）。佢放喺 `maigong-data` 呢個 volume 度，所以就算刪咗個 container、重新 build，啲數據都仲喺度。個 port 跟 `PORT` 環境變數，預設係 8000。

## 部署（Railway／Fly.io）

兩個都要你自己開帳戶，下面只係大概步驟。**SQLite 一定要放喺 persistent volume**，否則每次 deploy 都會清晒啲數據。另外，部署出去之後全世界都撳得到，而呢個 app 仲未有登入功能，所以上線之前一定要先加登入保護，或者只喺私人網絡度用。

**Railway**
1. 開一個新 project，揀「Deploy from GitHub repo」（佢會自動用個 Dockerfile）
2. 喺個 service 度加一個 Volume，mount path 設做 `/data`
3. Railway 會自動設 `PORT`，唔使改；喺 Networking 度開一個公開網址，就自動有 HTTPS

**Fly.io**
```bash
fly launch --no-deploy          # 會認到 Dockerfile，幫你出 fly.toml
fly volumes create maigong_data --size 1
```
喺 `fly.toml` 加：
```toml
[mounts]
  source = "maigong_data"
  destination = "/data"

[http_service]
  internal_port = 8000
```
然後 `fly deploy`。SQLite 只可以有一部機寫，所以要保持 1 部 machine（`fly scale count 1`）。

## API 一覽

| 方法 | 路徑 | 做咩 |
| --- | --- | --- |
| GET | `/` | 手機版介面（PWA） |
| GET | `/health` | 檢查服務係咪活住 |
| POST | `/items` | 新增物品（201；同名就 409；有數量會記一筆 `initial`） |
| GET | `/items?category=&low_only=` | 列出物品（按名排），可以按類別或者只睇就快用晒嘅 |
| GET | `/low-stock` | 列出要補貨嘅物品（數量 ≤ 最低數量） |
| GET | `/items/{id}` | 睇單一物品（冇就 404） |
| PATCH | `/items/{id}` | 改部分欄位 |
| DELETE | `/items/{id}` | 刪除物品同佢嘅出入記錄（204） |
| POST | `/items/{id}/adjust` | 加減存貨（正數＝買咗，負數＝用咗；減到負數就 400） |
| GET | `/items/{id}/movements` | 睇出入記錄（最新排先） |
| POST | `/receipts/scan` | 上載收據／櫃桶相（`file`、`kind` 係 `receipt` 或者 `shelf`），用設定咗嘅 provider 讀相，回建議改動，**唔會改存貨** |
| POST | `/receipts/apply` | 套用你確認咗嘅改動（全部一齊成功或者一齊失敗） |
