# Changelog

## 0.4.0 · Local build

- Choose between seven built-in domains or supply a custom Arabic and English glossary. New uploads default to General. The demo and existing API and CLI calls retain Healthcare.
- Preview terminology, save a preferred domain and use domain-specific instructions with the optional local judge.
- Record the chosen domain in history and reports, and prevent regression comparisons between different domains.

## 0.3.0 · Local build

- Select an installed Ollama model in New evaluation and save a preferred model in Settings. AI review remains off until selected for a run.
- Verify local model tags before submission, record the choice with the evaluation and provide refresh and offline states. An explicit server disable setting still blocks selection.
- Added an optional Windows CPU launcher using existing weights, a temporary loopback service and no automatic downloads.

## 0.2.1 · Local build

- Added optional paired bootstrap intervals for changes in BLEU, chrF2 and token F1 to the dashboard, CLI, API and regression JSON. Existing comparisons keep the same default behavior.
- Added independent batch calculations for metric parity tests and coverage for repeated sources, blank translations, reordered inputs and unavailable intervals.

## 0.2.0 · Local build

- Added scoring against independent labels, group-based development and held-out splits, category errors, critical misses, agreement, uncertainty and exploratory calibration.
- Added shared-reference corpus BLEU and chrF2, paired regression reports, optional command-line thresholds and offline checkpoint adapters.
- Added Validation, Regression tests and Activity log to the dashboard. Added sign-in, scoped assignments, independent votes and adjudication for an optional team pilot.
- Added migration 3, SQLite backup, verified restore, retention dry runs, a PostgreSQL CI job, expanded browser tests and a synthetic CPU benchmark.
- Older runs retain their original summaries in the local workspace. Back up before starting a new version. New panel data is separate from ordinary reviews.

## 0.1.0 · Initial local build

- Added local Arabic–English screening, optional lexical reference comparison and a configurable glossary.
- Added validated CSV and XLSX ingestion, batch processing, versioned FastAPI routes and the transaudit CLI.
- Added a React workspace with ten views, persistent history, model comparison, blind review and separate corrections.
- Added JSON, CSV, five-sheet Excel and browser print reports with rule and review provenance.
- Added an optional local Ollama adapter with strict structured evidence checks and explicit failure states.
- Added 52 bilingual synthetic examples, automated tests, deployment files and CI configuration.

See [verification](docs/verification.md) for local results and remaining verification gaps.
