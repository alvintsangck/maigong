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
uv run uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000/> for the app, or <http://127.0.0.1:8000/docs> for the API.

To use Claude instead, set `EXTRACTOR_PROVIDER=claude` and `ANTHROPIC_API_KEY`. Photos are then sent to Anthropic.

Run the tests with `uv run pytest`. They need no model or API key.

### On your phone

Start the server with `--host 0.0.0.0`, open `http://<your computer's IP>:8000` on the same Wi-Fi, then add it to the home screen. Browsers only allow offline caching over HTTPS or on `localhost`, so the app will not open offline this way.

### With Docker

```bash
docker build -t maigong .
docker run -d --name maigong -p 8000:8000 -v maigong-data:/data \
  -e OLLAMA_HOST=http://host.docker.internal:11434 maigong
```

The `maigong-data` volume holds the database. `OLLAMA_HOST` lets the container reach Ollama on a Mac or Windows host.

### Deploying

**Do not put this on the public internet yet: it has no login.** Anyone with the URL could read and change your inventory.

On a private network, any Docker host works. Keep `/data` on a persistent volume or each deploy wipes the database, and run a single instance because SQLite is a local file.

## Eval results

Run on 2026-12-20 with local `qwen3-vl:8b-instruct`, on 3 images with 13 products:

| Metric | Prompt v1 | Prompt v2 |
| --- | --- | --- |
| F1 | 96% | 96% |
| Precision | 93% | 93% |
| Recall | 100% | 100% |
| Quantity correct | 77% (10/13) | 92% (12/13) |

Read these numbers with care:

- **All 3 images are synthetic.** They are clean and few, so they do not show how well the model reads real receipts.
- **The rise from 77% to 92% is not proof of improvement.** Examples in the v2 prompt overlap with the test receipts, and the gain is only 2 products, one of which is in those examples. It needs a test on unseen photos.

See the [full report](evals/reports/2026-12-20-qwen3-vl-8b-v1-v2.md) for each mistake, and the [eval guide](evals/README.md) (in Cantonese) for the design and how to add your own receipts.

## Known limitations

- **No login,** as noted above.
- **Not tested on real receipts.**
- **Plastic bags are listed as products,** even though the v2 prompt says to skip them.
- **Pack sizes can be miscounted.** For 3 five-packs of instant noodles, the expected answer is 15 packs, but both prompts answered 3.
