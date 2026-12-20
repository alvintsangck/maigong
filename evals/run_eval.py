"""Run the receipt extractor over the golden set and score it.

Examples (run from the project folder):

    # See what a report looks like, with no model at all:
    uv run python -m evals.run_eval --dry-run

    # Score the default: local Ollama model, default prompt (needs Ollama running):
    uv run python -m evals.run_eval

    # Compare two prompts, two local models, or local vs Claude, on the same cases:
    uv run python -m evals.run_eval --config v1=qwen3-vl:8b-instruct,v1 --config v2=qwen3-vl:8b-instruct,v2
    uv run python -m evals.run_eval --config small=qwen3-vl:8b-instruct --config big=qwen3-vl:32b-instruct
    uv run python -m evals.run_eval --config local=qwen3-vl:8b-instruct --config claude=claude-opus-5-5

    # Re-score saved predictions after fixing a label (free, no API calls):
    uv run python -m evals.run_eval --rescore evals/results/<run>/predictions.json

A config is  label=model[,prompt[,effort]]  -- anything left out uses the
defaults in app/extract.py. Models starting with "claude" use the Claude
provider (needs ANTHROPIC_API_KEY; effort applies only there); anything else
is an Ollama model name. A config whose provider isn't ready is skipped.

Each run writes evals/results/<timestamp>/ with:
    report.md         the tables printed below, plus every miss and mistake
    predictions.json  exactly what the model returned, for --rescore
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app import extract
from evals.scoring import CaseScore, Summary, score_case, summarise

EVALS_DIR = Path(__file__).parent
MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}

# USD per million tokens (input, output), for a rough cost column only.
# Local Ollama models cost nothing per call.
# Check current prices at https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
}


# ---------------------------------------------------------------------------
# Loading the golden set
# ---------------------------------------------------------------------------


@dataclass
class Case:
    name: str
    image_path: Path
    expected: dict


def load_cases(cases_dir: Path, only: str | None = None) -> list[Case]:
    """Every sub-folder with one image.* and an expected.json is a case."""
    cases = []
    for folder in sorted(p for p in cases_dir.iterdir() if p.is_dir()):
        if only and only not in folder.name:
            continue
        images = [p for p in folder.iterdir() if p.stem == "image" and p.suffix.lower() in MEDIA_TYPES]
        expected_path = folder / "expected.json"
        if len(images) != 1 or not expected_path.exists():
            print(f"skip {folder.name}: needs exactly one image.(png|jpg|webp) and expected.json")
            continue
        expected = json.loads(expected_path.read_text(encoding="utf-8"))
        cases.append(Case(folder.name, images[0], expected))
    return cases


# ---------------------------------------------------------------------------
# Configs and extractors
# ---------------------------------------------------------------------------


@dataclass
class Config:
    label: str
    provider: str
    model: str
    prompt: str
    effort: str | None  # Claude only


def default_model() -> str:
    """The model the app itself would use (EXTRACTOR_PROVIDER / OLLAMA_MODEL / CLAUDE_MODEL)."""
    return extract.get_provider().model


def parse_config(text: str) -> Config:
    label, _, rest = text.partition("=")
    parts = [p.strip() for p in rest.split(",")] if rest else []
    model = parts[0] if len(parts) > 0 and parts[0] else default_model()
    prompt = parts[1] if len(parts) > 1 and parts[1] else extract.DEFAULT_PROMPT
    provider = extract.guess_provider(model)
    effort = (parts[2] if len(parts) > 2 and parts[2] else extract.DEFAULT_EFFORT) if provider == "claude" else None
    if prompt not in extract.PROMPTS:
        raise SystemExit(f"Unknown prompt {prompt!r} in --config {text!r}; have {sorted(extract.PROMPTS)}")
    return Config(label.strip() or model, provider, model, prompt, effort)


def make_provider(config: Config) -> extract.Provider:
    kwargs = {"effort": config.effort} if config.provider == "claude" else {}
    return extract.get_provider(config.provider, config.model, **kwargs)


def live_extract(case: Case, config: Config, usage: dict) -> list[dict]:
    """Call the provider exactly as the app does, and return plain dicts."""

    def add_usage(u: extract.Usage) -> None:
        usage["input_tokens"] += u.input_tokens
        usage["output_tokens"] += u.output_tokens

    result = make_provider(config).extract(
        case.image_path.read_bytes(),
        MEDIA_TYPES[case.image_path.suffix.lower()],
        case.expected.get("existing_items", []),
        kind=case.expected.get("kind", "receipt"),
        prompt_version=config.prompt,
        on_usage=add_usage,
    )
    return [i.model_dump() for i in result.items]


def fake_extract(case: Case, config: Config, usage: dict) -> list[dict]:
    """--dry-run: pretend to be a decent-but-imperfect model, so you can see
    every column of the report without spending anything. It copies the
    labels, then drops one item, gets one quantity wrong and invents one."""
    name_to_id = {i["name"]: i["id"] for i in case.expected.get("existing_items", [])}
    items = [
        {
            "name": e["name"],
            "quantity": e["quantity"],
            "unit": e["unit"],
            "matched_item_id": name_to_id.get(e.get("matches")),
            "source_text": "(dry run)",
        }
        for e in case.expected["items"]
    ]
    if len(items) > 1:
        items.pop()  # missed
    if items:
        items[0]["quantity"] += 1  # wrong quantity
    items.append({"name": "膠袋", "quantity": 1, "unit": "個", "matched_item_id": None, "source_text": "(dry run)"})
    return items


# ---------------------------------------------------------------------------
# Running and reporting
# ---------------------------------------------------------------------------


def run(cases: list[Case], configs: list[Config], extractor) -> dict:
    """Returns {label: {"config": ..., "cases": {case: {...prediction...}}}}."""
    runs: dict = {}
    for config in configs:
        print(f"\n== {config.label}: {config.provider} model={config.model} prompt={config.prompt}"
              + (f" effort={config.effort}" if config.effort else ""))
        per_case = {}
        for case in cases:
            usage = {"input_tokens": 0, "output_tokens": 0}
            started = time.perf_counter()
            try:
                items, error = extractor(case, config, usage), None
            except Exception as e:  # one bad case must not stop the whole run
                items, error = [], f"{type(e).__name__}: {e}"
            seconds = time.perf_counter() - started
            per_case[case.name] = {"items": items, "error": error, "seconds": round(seconds, 2), "usage": usage}
            print(f"  {case.name}: {len(items)} items in {seconds:.1f}s" + (f"  ERROR {error}" if error else ""))
        runs[config.label] = {"config": config.__dict__, "cases": per_case}
    return runs


def score_runs(runs: dict, cases: list[Case]) -> dict[str, list[CaseScore]]:
    by_name = {c.name: c for c in cases}
    scored = {}
    for label, run_data in runs.items():
        scores = []
        for case_name, pred in run_data["cases"].items():
            if case_name not in by_name:
                continue
            s = score_case(case_name, by_name[case_name].expected, pred["items"])
            s.error = pred.get("error")
            scores.append(s)
        scored[label] = scores
    return scored


def describe(c: dict) -> str:
    text = f"{c.get('provider', '?')} / {c['model']} / {c['prompt']}"
    return text + (f" / effort {c['effort']}" if c.get("effort") else "")


def pct(x: float | None) -> str:
    return "–" if x is None else f"{x * 100:.0f}%"


def cost(run_data: dict) -> tuple[str, str]:
    model = run_data["config"]["model"]
    local = run_data["config"].get("provider") == "ollama"
    inp = sum(c["usage"]["input_tokens"] for c in run_data["cases"].values())
    out = sum(c["usage"]["output_tokens"] for c in run_data["cases"].values())
    secs = sum(c["seconds"] for c in run_data["cases"].values())
    n = max(len(run_data["cases"]), 1)
    if model in PRICES and (inp or out):
        price_in, price_out = PRICES[model]
        dollars = (inp * price_in + out * price_out) / 1_000_000
        return f"${dollars:.4f} ({inp:,} in / {out:,} out)", f"{secs / n:.1f}s"
    if local:
        return f"$0 local ({inp:,} in / {out:,} out)", f"{secs / n:.1f}s"
    return "–", f"{secs / n:.1f}s"


def render_report(runs: dict, scored: dict[str, list[CaseScore]], cases: list[Case], title: str) -> str:
    labels = list(scored)
    summaries: dict[str, Summary] = {label: summarise(scored[label]) for label in labels}
    lines = [f"# {title}", "", f"{len(cases)} cases · {datetime.now():%Y-%m-%d %H:%M}", ""]

    lines += ["## Summary", "", "| metric | " + " | ".join(labels) + " |", "|---" * (len(labels) + 1) + "|"]
    rows = [
        ("provider / model / prompt", lambda l: describe(runs[l]["config"])),
        ("**F1** (name match)", lambda l: pct(summaries[l].f1)),
        ("precision (not invented)", lambda l: pct(summaries[l].precision)),
        ("recall (not missed)", lambda l: pct(summaries[l].recall)),
        ("quantity correct", lambda l: pct(summaries[l].quantity_accuracy)),
        ("unit correct", lambda l: pct(summaries[l].unit_accuracy)),
        ("linked to right item", lambda l: pct(summaries[l].match_accuracy)),
        ("missed items", lambda l: str(summaries[l].missed)),
        ("invented items", lambda l: str(summaries[l].invented)),
        ("cases with errors", lambda l: str(summaries[l].errors)),
        ("est. cost (all cases)", lambda l: cost(runs[l])[0]),
        ("avg seconds / case", lambda l: cost(runs[l])[1]),
    ]
    for name, fn in rows:
        lines.append(f"| {name} | " + " | ".join(fn(l) for l in labels) + " |")
    lines += [
        "",
        "Quantity, unit and link are measured only over items that were found, "
        "so read them together with recall.",
        "",
    ]

    lines += ["## Per case (F1 · quantity correct)", "", "| case | " + " | ".join(labels) + " |",
              "|---" * (len(labels) + 1) + "|"]
    for case in cases:
        cells = []
        for label in labels:
            s = next((x for x in scored[label] if x.case == case.name), None)
            if s is None:
                cells.append("–")
                continue
            qty = sum(p.quantity_ok for p in s.pairs)
            cells.append("error" if s.error else f"{pct(s.f1)} · {qty}/{len(s.pairs)}")
        lines.append(f"| {case.name} | " + " | ".join(cells) + " |")

    lines += ["", "## Details", ""]
    for label in labels:
        lines += [f"### {label}", ""]
        problems = False
        for s in scored[label]:
            notes = []
            if s.error:
                notes.append(f"error: {s.error}")
            notes += [f"missed **{e['name']}** ({e['quantity']} {e['unit']})" for e in s.missed]
            notes += [f"invented **{p['name']}** ({p['quantity']} {p.get('unit')}) from “{p.get('source_text', '')}”"
                      for p in s.invented]
            for p in s.pairs:
                if not p.quantity_ok or not p.unit_ok:
                    notes.append(f"**{p.expected['name']}**: got {p.predicted['quantity']} {p.predicted.get('unit')}, "
                                 f"expected {p.expected['quantity']} {p.expected['unit']}")
                if not p.match_ok:
                    notes.append(f"**{p.expected['name']}**: linked to item id {p.predicted.get('matched_item_id')}, "
                                 f"expected {p.expected.get('matches')!r}")
            if notes:
                problems = True
                lines.append(f"- `{s.case}`")
                lines += [f"  - {n}" for n in notes]
        if not problems:
            lines.append("No mistakes.")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", action="append", default=[], help="label=model[,prompt[,effort]]; repeat to compare")
    ap.add_argument("--cases", type=Path, default=EVALS_DIR / "cases")
    ap.add_argument("--only", help="only run cases whose folder name contains this")
    ap.add_argument("--out", type=Path, default=EVALS_DIR / "results")
    ap.add_argument("--dry-run", action="store_true", help="fake predictions, no API calls")
    ap.add_argument("--rescore", type=Path, help="re-score a saved predictions.json, no API calls")
    args = ap.parse_args(argv)

    cases = load_cases(args.cases, args.only)
    if not cases:
        print(f"No cases found in {args.cases}")
        return 1

    if args.rescore:
        runs = json.loads(args.rescore.read_text(encoding="utf-8"))
        title = f"Re-scored {args.rescore}"
    else:
        configs = [parse_config(c) for c in args.config] or [parse_config("default=")]
        if args.dry_run:
            extractor, title = fake_extract, "Receipt eval (DRY RUN – fake predictions)"
        else:
            ready = []
            for config in configs:
                ok, why = make_provider(config).available()
                if ok:
                    ready.append(config)
                else:
                    print(f"skip {config.label} ({config.provider} {config.model}): {why}")
            if not ready:
                print("No provider is ready, so nothing was run.\n"
                      "  Try:  uv run python -m evals.run_eval --dry-run")
                return 2
            configs, extractor, title = ready, live_extract, "Receipt eval"
        runs = run(cases, configs, extractor)

    scored = score_runs(runs, cases)
    report = render_report(runs, scored, cases, title)

    out_dir = args.out / datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.md").write_text(report, encoding="utf-8")
    (out_dir / "predictions.json").write_text(json.dumps(runs, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n" + report.split("## Details")[0].rstrip())
    print(f"\nFull report: {out_dir / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
