"""Scored evals against the real model. Run on the Sprite (the LLM gateway only works there):

cd ~/relay-app/current && set -a && . ~/.relay.env && set +a && .venv/bin/python -m evals
"""

import sys
from collections import Counter
from datetime import UTC, datetime

from app.ai.embeddings import FastEmbedService
from app.ai.models import create_chat_model
from app.config import Settings
from evals.harness import NOW, run_suite
from evals.scenarios import suite


def main() -> int:
    settings = Settings.from_env()
    only = set(sys.argv[1:])
    if only:
        suite.scenarios = [s for s in suite.scenarios if s.id in only]
    embedder = FastEmbedService(settings.embed_model, settings.embed_cache)
    results = run_suite(suite, settings, embedder, create_chat_model(settings))

    total, passed = Counter(), Counter()
    for r in results:
        total[r.scenario.category] += 1
        passed[r.scenario.category] += r.passed
    overall = sum(passed.values())

    print("\n## Relay eval results\n")
    print(f"Model `{settings.llm_model}` · {datetime.now(UTC):%Y-%m-%d %H:%M} UTC · fixed clock {NOW}\n")
    print("| Category | Passed |\n|---|---|")
    for cat in total:
        print(f"| {cat} | {passed[cat]}/{total[cat]} |")
    print(f"| **Overall** | **{overall}/{len(results)} ({overall / len(results):.0%})** |\n")
    print("| ID | Scenario | Result | Detail |\n|---|---|---|---|")
    for r in results:
        detail = (r.error or r.detail).replace("|", "\\|").replace("\n", " ")[:160]
        print(f"| {r.scenario.id} | {r.scenario.title} | {'✅' if r.passed else '❌'} | {detail} |")
    return 0 if overall == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
