# Local verification · 30 December 2026

The tests use invented feedback only. The Windows workstation had Python 3.13.12, Node 24.12.0 and Chrome 158. Dependencies came from installed packages and local caches because network installation was unavailable. The virtual environment inherited installed Python packages. The project was installed in editable mode. No model weights were downloaded.

| Check | Observed outcome |
| --- | --- |
| Python unit, integration and acceptance tests (0.4.0) | 144 passed, 1 skipped. The only skip requires a disposable PostgreSQL service. |
| Ruff lint and format checks | Passed |
| Python dependency consistency | pip check passed |
| Local startup | Uvicorn served the built UI, /health, /docs, /openapi.json and the sample, label and session endpoints on 127.0.0.1:8000 with HTTP 200. |
| Frontend | Fresh npm ci from the lockfile using cached packages, TypeScript check and Vite production build passed |
| Browser | Both single-user and team Playwright suites against real Uvicorn and a temporary SQLite database passed. Demo import, XLSX upload, model charts, evidence, correction, refresh, blind/reveal across refresh, three report downloads, print-to-PDF generation, navigation and dark mobile layout were exercised. |
| CLI and API | Matching per-model summaries. The requested CLI command produced summary.json, findings.csv, report.json and report.xlsx. |
| Default row ceiling | 5,000 synthetic rows × 3 columns in 3.995 seconds, pinned to two logical CPUs. See scope below. |
| Docker Compose | Configuration validation passed. Startup blocked by access denied on Docker Desktop's Linux engine pipe. Image build and runtime are unverified. |
| CI and PostgreSQL | Configuration supplied. Hosted CI and PostgreSQL were not run locally. |

## Domain selection in 0.4.0

Synthetic tests covered accepted and missing terms in all seven built-in domains, isolation of Healthcare rules, invalid input, custom alternatives, report fields, CLI parity and mismatched domain comparisons. Ruff, dependency checks, the production UI build and both Chrome suites passed. Browser tests covered the Healthcare demo, General uploads, a saved Finance preference, editing a custom glossary, mobile layout and the judge focus in a scripted request. A separate local CPU run with the installed `gemma3:1b` completed one synthetic General example using prompt version 2. These checks establish workflow behavior only. Domain accuracy requires independent bilingual evaluation.

## Local model picker in 0.3.0

- Both Chrome suites passed. The single-user suite used a loopback fixture to check offline and empty inventories, retry, browser preference persistence, a per-run override, mobile layout, model selection before upload and the report. Team tests checked restricted access. Python tests covered remote-backed and embedding-only models, hidden and deleted tags, invalid endpoints, malformed responses and unavailable services.
- A separate live Chrome check used the CPU launcher on a temporary port, a temporary database and the default Windows Ollama model folder. The picker listed 15 local tags. The browser selected `gemma3:1b`, ran one synthetic Arabic greeting and verified the chosen tag and completed semantic check in the JSON report. This verifies the integration only.
- With GPU startup a separate `gemma3:1b` request timed out. A `gemma3:270m` trial returned invalid output. A successful model listing cannot guarantee useful responses. Check judge failures and coverage in Reports.

## Release checks and metric parity

The extracted 0.2.0 source archive matched all 68 project files in its manifest. An initial offline install could not locate Vite in the default sandbox cache. Selecting the populated local npm cache installed 82 packages from the unchanged lockfile. TypeScript, Vite, both Chrome suites, seven HTTP checks, the Python suite (101 passed, one PostgreSQL skip), compare, label generation, validation, regression, temporary team accounts, retention preview, SQLite backup and restore passed. All databases created for these checks were isolated from the existing project database.

For 0.2.1, a separate batch implementation in `tests/test_metric_parity.py` matched the streaming BLEU and chrF2 values to four decimals for all three synthetic columns and four edge cases. The test implementation consumes individual n-gram matches and calculates the metrics independently. This checks the project's own conventions. It does not establish agreement with a third-party package or with human judgments.

With the sample columns A as baseline and B as current, 39 scored reference pairs in 39 source groups produced these changes. Both Chrome suites exercised the optional interval display and downloaded the regression JSON.

| Metric | Change | 95% paired bootstrap interval |
| --- | ---: | ---: |
| BLEU | −70.1971 | −82.0902 to −57.1074 |
| chrF2 | −54.7722 | −65.8461 to −40.7223 |
| Token F1 | −0.3818 | −0.4738 to −0.2984 |

These are synthetic examples. The calculation used 1,000 resamples and seed 42. Tests cover identical columns, reversed comparisons, reordered IDs, repeated sources, blanks, absent references and insufficient groups. The interval option is disabled by default.

## Additional checks for 0.2.0

- Chrome downloaded the scripted annotations and validated 36 of 156 demo candidates. It compared two columns, downloaded the regression output, inspected activity and tested manager sign-in, two masked submissions, adjudication and validation. Only one candidate was resolved in the separate interactive panel test.
- The CLI and API tests checked stale candidate hashes, duplicate annotations, group leakage, changed rule signatures, matched-subset coverage, empty denominators and regression limits. On the demonstration alone, 35 scores decreased and 17 tied from model_a to model_b, including 17 newly critical rows. These columns intentionally contain different errors.
- SQLite tests covered workspace isolation, duplicate votes, version 2 to 3 schema migration, cascade deletion, a restart with a persisted running job, four simultaneous edits of one revision, dry-run retention and backup/restore. One edit was saved and three conflicts were returned.
- `python scripts/benchmark.py --rows 5000 --cpus 2` repeated the bundled 52 sources with new IDs. One Windows run used two logical CPUs and batches of 50. The interval covers CSV parsing, mapping, rules, reference metrics, database writes and summary. It excludes fixture generation, schema setup, HTTP transfer, optional AI and report exports. The run processed 15,000 candidates at 1,251.53 source rows per second. Peak process working set was 102.45 MiB and the temporary SQLite file was 7.43 MiB. Repeat on the target hardware with representative input sizes before sizing a deployment.
- The only skipped Python test was `tests/test_team.py::test_postgresql`. The optional driver and disposable server were unavailable. CI includes this test with PostgreSQL 16. Docker Compose configuration passed, while Docker Desktop denied the engine connection before build. The hosted pipeline was not invoked.
- Optional COMET, COMETKiwi and embedding adapters were tested with injected scorers and missing-path checks only. No matching local runtimes and weights were available. The demonstration labels are scripted. There is no independent bilingual study or calibrated production threshold.

## Synthetic sample

52 sources × 3 candidates give 156 translations, with 39 references per model. Rules produced 59 findings on 53 translations, including 26 critical translations. The 20-row test uses a separate fixture and verifies exactly 60 candidates.

| Column | Flagged rows | Critical rows | Blank | Heuristic mean |
| --- | ---: | ---: | ---: | ---: |
| model_a | 0/52 | 0/52 | 0/52 | 100.00 |
| model_b | 35/52 | 17/52 | 1/52 | 80.00 |
| model_c | 18/52 | 9/52 | 2/52 | 87.98 |

These are scripted example columns, not real model benchmarks. Some references reuse the wording of A. Do not interpret the means or overlaps as validated accuracy.

## Local judge

A live smoke test used a previously installed gemma3:1b through an isolated loopback Ollama process on S001, candidate C. It returned two structurally valid but incorrect omissions and missed the unsupported hospital-cleanliness claim. Quote checks validate provenance only. They cannot validate the model's interpretation. This single example cannot estimate general quality. Separate tests inject scripted provider responses, including a correct unsupported-addition fixture, fabricated quotes, model absence, redirects, timeout and cancellation.

The local judge remains disabled by default. Human review and independent calibration are required before relying on semantic suggestions.
