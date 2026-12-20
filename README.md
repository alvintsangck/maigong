# 米缸 MaiGong

屋企存貨 API：米缸就嚟見底嗰陣，提你要補貨。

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

## 跑測試

```bash
uv run pytest -q
```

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

兩個都要你自己開帳戶，下面只係大概步驟。**SQLite 一定要放喺 persistent volume**，否則每次 deploy 都會清晒啲數據。另外，部署出去之後全世界都撳得到，而呢個 app 仲未有登入功能，所以上線之前最好加返密碼保護，或者只喺私人網絡度用。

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
