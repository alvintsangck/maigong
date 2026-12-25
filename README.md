# 米缸 MaiGong

MaiGong ("rice jar") is a home inventory app for a Hong Kong household. It tracks what is in stock, warns when something is running low, and reads receipt or shelf photos with a vision model. The model runs locally through Ollama by default, with Claude as an option.

Built with FastAPI, SQLModel, SQLite and a mobile PWA.

```mermaid
flowchart LR
    PWA["Mobile PWA"] --> API["FastAPI"]
    API --> DB[("SQLite")]
    API --> EX["Photo reader"]
    EX -->|default| OLL["Local Ollama"]
    EX -.->|optional| CL["Claude API"]
    EVAL["Eval runner"] --> EX
```

## Design decisions

- **The model only suggests.** You review and edit every proposed change before stock is updated, because the model still makes mistakes.
- **Local by default.** With Ollama, photos never leave your machine and reading them is free.
- **The eval runs the same photo-reading code as the app,** so its scores describe what the app really does. Scoring is kept separate from the app's own item matching, so a bug in one cannot hide in the other.

## Run it

You need [uv](https://docs.astral.sh/uv/) and, for photo scanning, [Ollama](https://ollama.com/). Everything else works without Ollama.

```bash
brew install uv ollama
brew services start ollama
ollama pull qwen3-vl:8b-instruct    # about 6 GB
cp .env.example .env                # then fill it in, see Login below
uv run --env-file .env uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000/> for the app, or <http://127.0.0.1:8000/docs> for the API once you have logged in.

To use Claude instead, set `EXTRACTOR_PROVIDER=claude` and `ANTHROPIC_API_KEY`. Photos are then sent to Anthropic.

Run the tests with `uv run pytest`. They need no model or API key.

### Login

The household shares one password. Set these in `.env`:

- `MAIGONG_PASSWORD`: the password, at least 12 characters.
- `MAIGONG_SECRET`: protects login sessions. Generate it with `openssl rand -hex 32`.
- `MAIGONG_COOKIE_SECURE`: keep `true` on HTTPS. Set it to `false` when you open the app over plain `http://`, such as from a phone on home Wi-Fi or in Safari on `localhost`. Otherwise you return to the login screen right after logging in.

The app refuses to start without a password and secret, so it cannot run unprotected by accident. Changing either one logs everyone out.

Too many wrong passwords block new logins for a while. There is also a limit across all devices, because client addresses can be faked, so someone guessing passwords can briefly lock the family out. Devices already logged in are not affected.

### On your phone

Set `MAIGONG_COOKIE_SECURE=false`, start the server with `--host 0.0.0.0`, open `http://<your computer's IP>:8000` on the same Wi-Fi, then add it to the home screen. Browsers only allow offline caching over HTTPS or on `localhost`, so the app will not open offline this way.

### With Docker

```bash
docker build -t maigong .
docker run -d --name maigong -p 8000:8000 --env-file .env -v maigong-data:/data \
  -e OLLAMA_HOST=http://host.docker.internal:11434 maigong
```

The `maigong-data` volume holds the database. `OLLAMA_HOST` lets the container reach Ollama on a Mac or Windows host. Do not put quotes around values in `.env`, because Docker treats them as part of the value.

### Deploying

- Use HTTPS and keep `MAIGONG_COOKIE_SECURE=true`.
- Set a new password and secret in the host's secret settings. Do not reuse your local ones.
- Keep `/data` on a persistent volume, or each deploy wipes the database.
- Run a single instance, because the database is a local file and the wrong-password count is kept in memory.
- Photo scanning needs an Ollama server the host can reach, or Claude.

## Eval results

The model copies receipt lines well but is unreliable at working out quantities, so code multiplies pack sizes, ignores printed weights and lengths, and drops carrier bags. The first two rules were tested with local `qwen3-vl:8b-instruct` on 2026-12-24, on 3 new receipts whose answers were fixed before any model saw them:

| Rule | Quantity correct before | After |
| --- | --- | --- |
| Pack sizes and carrier bags | 62% (8/13) | 85% (11/13) |
| Weights are not quantities | 79% (11/14) | 100% (14/14) |

The two rows use different receipts, so do not compare them with each other. Precision and recall were 93% throughout.

**Treat the numbers as a rough guide.** One product is worth about 7 points, and every image is synthetic and clean, so real receipts may do worse.

See the [results for the rules](evals/RESULTS-receipt-rules.md) for each mistake, the earlier [v2 and v3 prompt comparison](evals/RESULTS-v3.md) and [v1 and v2 report](evals/reports/2026-12-20-qwen3-vl-8b-v1-v2.md), and the [eval guide](evals/README.md) for the design and how to add your own receipts.

## Known limitations

- **One shared password.** There are no separate accounts, so you cannot see who changed what. Removing one device means changing the password, which logs everyone out.
- **Barely tested on real receipts.** On 3 real receipts with 18 products, cropping the photo to the product lines raised the products found from 11 to 15. This was a single run, and the receipts are private. Heavily abbreviated names, such as `PVLE PURE CRTN` (creatine), are copied correctly but still guessed wrong.
- **A new product can be linked to the wrong existing item.** The review screen warns when the names look unrelated, which caught 4 of 5 wrong links in [testing](evals/RESULTS-linking.md). It misses names that share a character, such as 錫紙 and 保鮮紙.
- **Product names can be misread.** On 3 receipts of hardware and craft goods, 2 of 15 products got a wrong name, such as 竹籃 (basket) for 竹籤 (skewers).
