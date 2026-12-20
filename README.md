# 米缸 MaiGong

屋企存貨 API：米缸就嚟見底嗰陣，提你要補貨。

## 安裝同起動

```bash
brew install uv          # 未有 uv 先要裝
uv sync                  # 裝好 Python 同所有依賴
uv run uvicorn app.main:app --reload
```

起咗之後打開 <http://127.0.0.1:8000/docs> 就可以喺瀏覽器度試晒啲 API。

預設資料庫係 `./inventory.db`（SQLite），想用第個就設 `DATABASE_URL` 環境變數。

## 跑測試

```bash
uv run pytest -q
```

## 加新依賴

```bash
uv add 套件名            # 正式依賴
uv add --dev 套件名      # 只係開發用
```

## API 一覽

| 方法 | 路徑 | 做咩 |
| --- | --- | --- |
| GET | `/health` | 檢查服務係咪活住 |
| POST | `/items` | 新增物品（201；同名就 409；有數量會記一筆 `initial`） |
| GET | `/items?category=&low_only=` | 列出物品（按名排），可以按類別或者只睇就快用晒嘅 |
| GET | `/low-stock` | 列出要補貨嘅物品（數量 ≤ 最低數量） |
| GET | `/items/{id}` | 睇單一物品（冇就 404） |
| PATCH | `/items/{id}` | 改部分欄位 |
| DELETE | `/items/{id}` | 刪除物品同佢嘅出入記錄（204） |
| POST | `/items/{id}/adjust` | 加減存貨（正數＝買咗，負數＝用咗；減到負數就 400） |
| GET | `/items/{id}/movements` | 睇出入記錄（最新排先） |
