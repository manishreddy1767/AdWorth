# AdWorth — evidence-grounded advertising budget allocation

AdWorth combines retrieval over the supplied SQLite/CSV corpus and local creative
media, LLM interpretation and enrichment, constrained numerical optimization, and
an independent evaluator. The optimizer uses the requested success event, spend,
secondary limits, eligibility, evidence cutoffs, financial terms and available
capacity. Recorded A/B comparisons are evaluated separately; proposed experiments
are explicitly distinguished from completed comparisons. Unsupported spending
remains unallocated. The evaluator checks evidence identifiers, temporal integrity,
comparison and experiment arithmetic, eligibility, constraints and budget balance.

## Setup and reproduction

Extract this archive directly into a `code/` directory beside the supplied
`dataset/` directory. Run the following from their parent directory. Python 3.12
was used in development.

1. Install dependencies: `python -m pip install -r code/requirements.txt`.
2. Copy `code/.env.example` to `.env` at the parent directory and provide your
   own authorized Gemini-compatible API key and model configuration.
3. Ensure the supplied request CSVs, SQLite databases, campaign briefs and media
   files are present under `dataset/`.

The submitted run used the models `gemini-3.5-flash-lite`, `gemini-3.5-flash-lite`, and `gemini-3.5-flash-lite`.
Use a new run name for a fresh run. Example (Git Bash or a POSIX shell):

```bash
ADWORTH_FAST_GENERATION=1 ADWORTH_EVAL_MODE=deterministic ADWORTH_FAST_MEDIA_FRAMES=2 LLM_MIN_REQUEST_INTERVAL_SECONDS=61 python code/main.py --batch-size 12 --repair-attempts 0 --delay 0 --run-name reproduced && python -c "import shutil; shutil.copyfile('.adworth_runs/reproduced/output.csv', 'output.csv')"
```

The copy is a byte-for-byte publication of the actual generated CSV, not a
post-processing or row-matching step. Resume an interrupted run with the same
name and model configuration. Optional full semantic evaluation uses
`ADWORTH_EVAL_MODE=full`; hybrid uses `hybrid` and a configurable sample rate.

## Submitted execution and limitations

- Scored coverage: 500 requests.
- Internal verdict counts: {'pass': 499, 'fail': 1}.
- Semantic plus deterministic assessments: 6.
- Deterministic-only assessments: 494.
- The initial completed cases used the standard pipeline; remaining cases used
  the single-call fast campaign agent after provider quota constraints. Some
  individual invalid/missing enrichments can fall back to the actual computed
  evidence-backed baseline. Generation selection and media inspection are logged
  in the scored traces.
- The fast agent reads local image/video files and may attach a bounded selection
  of frames; metadata-only inspection does not establish visual semantic content.
- The reproduction command runs the fast path from a clean checkpoint. It is
  not guaranteed to reproduce the exact mixed-mode historical run byte-for-byte.
  Model outputs are nondeterministic. Costs and recorded token usage for the
  submitted run are documented in evaluation/usage_report.md. Provider quota
  and availability may affect future runs.
- Internal scores are not official HackerRank scores; deterministic-only
  mechanical checks are not independent semantic judgments.

## Archive contents

- main.py: resumable orchestration, case checkpoints, bounded repair.
- agents/, tools/, schemas/, planning/, infrastructure/: implementation.
- evaluation/: evaluator source and actual scored evaluation and usage reports.
- traces/scored_runs/: scored runtime JSONL traces.
- tests/: regression tests (run `python -m pytest code/tests/ -q` with supplied data).

Credentials, supplied datasets, caches and virtual environments are excluded.
