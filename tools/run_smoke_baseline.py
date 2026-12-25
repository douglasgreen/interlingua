"""Run the Phase 5 smoke round-trip baseline or validate the smoke corpus.

Example (OpenAI-compatible endpoint):

    python tools/run_smoke_baseline.py \
        --model your-model-name \
        --base-url https://example.invalid/v1 \
        --output docs/reports/phase5/smoke-baseline.json

The API key is read from the environment variable named by ``--api-key-env``
(default ``OPENAI_API_KEY``). Use ``--dry-run`` to validate the corpus and
print counts without making any network requests.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from interlingua import (  # noqa: E402
    OpenAICompatibleTranslator,
    SMOKE_CORPUS_PATH,
    load_smoke_corpus,
    run_smoke_corpus,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--corpus",
        type=pathlib.Path,
        default=SMOKE_CORPUS_PATH,
        help="Path to the smoke corpus JSON (default: bundled smoke corpus)",
    )
    parser.add_argument("--model", help="Target chat-completions model name")
    parser.add_argument(
        "--base-url",
        help="OpenAI-compatible API base URL (default: OPENAI_API_BASE env or api.openai.com/v1)",
    )
    parser.add_argument(
        "--api-key-env",
        default="OPENAI_API_KEY",
        help="Environment variable containing the API key (default: OPENAI_API_KEY)",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.0,
        help="Sampling temperature (default: 0.0)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=120.0,
        help="Request timeout in seconds (default: 120)",
    )
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=None,
        help="Optional max_tokens parameter for the chat-completions request",
    )
    parser.add_argument(
        "--target-language",
        default=None,
        help="Override target language code (default: source language for round-trip)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Run only the first N corpus items (documents then probes)",
    )
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        default=None,
        help="Write the JSON evaluation report to this path",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate the corpus and print metadata without calling a model",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    corpus = load_smoke_corpus(args.corpus)
    if args.dry_run:
        summary: dict[str, Any] = {
            "corpus": str(args.corpus),
            "corpus_version": corpus.corpus_version,
            "documents": len(corpus.documents),
            "probes": len(corpus.probes),
            "languages": list(corpus.languages),
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if not args.model:
        print("error: --model is required unless --dry-run is used", file=sys.stderr)
        return 2
    api_key = os.environ.get(args.api_key_env)
    if not api_key:
        print(
            f"error: API key environment variable {args.api_key_env!r} is not set",
            file=sys.stderr,
        )
        return 2
    translator = OpenAICompatibleTranslator(
        args.model,
        base_url=args.base_url,
        api_key=api_key,
        temperature=args.temperature,
        timeout=args.timeout,
        max_tokens=args.max_tokens,
    )
    report = run_smoke_corpus(
        translator,
        corpus=corpus,
        target_language=args.target_language,
        limit=args.limit,
    )
    payload = report.to_dict()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(payload["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
