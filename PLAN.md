# Implementation checklist

- [x] Read the project brief and verify the workspace.
- [x] 1. Parse CSV/XLSX, preview and map columns, implement rules, evidence, reference comparison, summaries, CLI and versioned API.
- [x] 2. Persist runs and reviews, add blind review, exports, React workspace and workflow tests.
- [x] 3. Add opt-in local judge and semantic adapters after testing the core.
- [x] Add local Ollama model discovery, browser preferences, per-run model selection and a Windows CPU launch option.
- [x] Add domain selection, run-specific glossaries, judge guidance and report metadata.
- [x] 4. Implement independent label import, agreement, development calibration and held-out evaluation.
- [ ] Obtain independent bilingual labels for a separate authorized study and review any release thresholds.
- [x] 5. Implement corpus metrics, frozen cohorts, model regression and offline checkpoint adapters.
- [x] Cross-check BLEU and chrF2 with a separate batch implementation. Add optional paired bootstrap intervals for the reference metrics.
- [x] 6. Add authenticated team workspaces, assignment, adjudication, audit and recovery tools.

## Handoff

- [x] Check matching CSV and XLSX examples, evidence, model counts and CLI / API parity.
- [x] Verify review persistence, blind aliases and downloadable exports in Chrome.
- [x] Check TypeScript, production build, API documentation, tests and local startup on port 8000.
- [x] Validate the Compose configuration and run a live synthetic Ollama smoke test.
- [ ] Run the container build on an accessible Docker engine. The local Docker named pipe denied access.
- [x] Add a PostgreSQL service job, migration regression tests, simultaneous review tests and two-CPU benchmark.
- [x] Verify team assignment, workspace isolation, adjudication, retention and SQLite recovery.
- [x] Verify the 0.2.0 archive from a fresh extraction with cached npm packages, both Chrome suites and isolated CLI and recovery checks.
- [ ] Run PostgreSQL tests with a disposable service and verify hosted CI after repository authorization.
- [ ] Validate optional checkpoints with approved offline weights and suitable hardware.

See ROADMAP.md for release gates. Record actual verification in docs/verification.md.


