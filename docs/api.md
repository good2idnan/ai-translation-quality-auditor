# HTTP API

Start the application, open [the local endpoint reference](http://127.0.0.1:8000/docs), or retrieve [OpenAPI JSON](http://127.0.0.1:8000/openapi.json). Browser requests must use the same origin. Use these examples from the repository root in a POSIX shell.

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/health` | Service status and version |
| GET | `/api/v1/settings` | Checks, limits, weights, domain profiles (`domains`), `glossary_limits`, legacy Healthcare glossary, configured judge default (`judge`) and model selection permission (`judge_picker`) |
| GET | `/api/v1/judge/models` | Returns verified local Ollama tags in `models` with `name` and optional `size` in bytes, plus a server `default` tag or null |
| GET | `/api/v1/sample` | Download the synthetic CSV |
| POST | `/api/v1/preview` | Multipart file. Returns headers, suggestions, digest, count and up to five rows |
| POST | `/api/v1/runs` | Multipart file and mapping JSON string, optional `domain`, `custom_glossary`, comma-separated checks, `judge` boolean and `judge_model` tag. Returns 202 |
| GET | `/api/v1/runs` | Run history with offset and limit |
| GET | `/api/v1/runs/{id}` | Run status, counts, configuration and alias mapping. Use blind=true for masked metadata |
| GET | `/api/v1/runs/{id}/rows` | Matching source rows and all their candidates |
| PUT | `/api/v1/runs/{id}/rows/{position}/review` | Replace one candidate's review using its current row revision |
| POST | `/api/v1/runs/{id}/cancel` | Request cooperative cancellation |
| GET | `/api/v1/runs/{id}/export/{kind}` | Download csv, json or xlsx once processing ends |
| DELETE | `/api/v1/runs/{id}?confirm=true` | Permanently remove the saved run and its rows |

## Domain fields

Use `general`, `healthcare` (default), `finance`, `legal`, `ecommerce`, `hospitality`, `government` or `custom`. For example, add `-F domain=finance` to a run request. Only `domain=custom` accepts and requires `custom_glossary` and the terminology check. Send the glossary as a JSON string in a form field, for example `-F 'custom_glossary=[{"ar":"شحنة","en":"shipment | consignment"}]'`. Supply 1–50 distinct Arabic terms with up to 80 printable characters per field. Invalid combinations return 422.

History includes `domain_label`. Full run metadata captures `config.domain` (id, label and judge focus) and `config.rules.glossary`. Older runs without a domain use the original Healthcare behavior. CSV includes the domain ID. The Excel Run settings sheet and JSON report preserve the evaluation configuration.

## Optional team and research routes

The default single-user session acts as manager of the local workspace. With a roster configured, post a JSON body containing `key` to the login route and keep its session cookie for subsequent requests. All original audit routes require manager access. Only assigned reviewers and adjudicators can open their tasks. Missing sessions return 401, disallowed roles return 403, and inaccessible runs return 404. The UI, API schema and health check contain no private run data and remain public on loopback.

| Method | Path under `/api/v1` | Behavior |
| --- | --- | --- |
| GET | `/session` | Team mode and current member, or null if signed out |
| POST | `/login`, `/logout` | Establish or end a local session |
| GET | `/sample/labels` | Scripted annotations for the three-column demo |
| GET | `/runs/{id}/labels` | Download a full template, set `per_stratum=5` to sample or `panel=true` for collected ballots |
| POST | `/runs/{id}/validation` | Multipart JSON file under `file`, or empty request to use panel decisions |
| GET | `/runs/{id}/regression` | Compare `baseline` run ID and `left` model to this run's `right` model. Optional `bootstrap=true` adds 95% intervals for the reference metric changes |
| GET | `/team/members` | Workspace names and roles, excluding credentials |
| POST | `/runs/{id}/panel` | Assign two reviewers and one adjudicator using JSON keys `first`, `second` and `adjudicator` |
| GET | `/runs/{id}/panel` | Frozen assignment, totals, progress and disputes, or null |
| GET | `/team/tasks` | Current user's assigned runs |
| GET | `/team/tasks/{id}` | Next anonymous candidate, or zero remaining |
| POST | `/team/tasks/{id}` | Submit a JSON ballot with `position`, `alias`, `rating` and optional `comment`. A duplicate yields 409 |
| GET | `/activity` | Manager event history, newest first, with `offset` and `limit` up to 200 |

## Upload and compare

```bash
BASE=http://127.0.0.1:8000/api/v1
curl -fsS -F file=@examples/sample.csv "$BASE/preview"

RUN=$(curl -fsS -F file=@examples/sample.csv \
  -F 'mapping={"source":"source_ar","id":"id","reference":"reference_en","models":["model_a","model_b","model_c"]}' \
  "$BASE/runs" | python -c 'import json,sys; print(json.load(sys.stdin)["id"])')

curl -fsS "$BASE/runs/$RUN"
curl -fsS "$BASE/runs/$RUN/rows?severity=critical&different=true&limit=5"
curl -fsS "$BASE/runs/$RUN/rows?blind=true&limit=1"
```

Preview and execution take independent file uploads. No upload token or persistent copy of the original is kept. Poll the run resource while status is running or judging. Rule progress is processed / total. Local judge progress is config.judge.processed / total when enabled.

To request semantic review, fetch `GET /api/v1/judge/models` and submit `judge=true` with the exact `judge_model` tag from that list. Omit both fields for rules only. When a server default is explicitly configured, `judge=true` alone retains its previous behavior. The selected tag is checked again before a run starts and saved as `config.judge.model`. The server rejects a stale or unsupported selection with 422. Discovery returns 403 when disabled or 503 if it cannot verify the inventory. No browser-supplied endpoint is used. Discovery makes metadata requests only.

Row filters include q, model, severity, category, status, different and blind. Use the exact category spelling returned by the API. Use aliases in blind mode. Sort by position, score (minimum in the selected subset) or flags, with desc=true for reverse order. Offset is zero-based, source position is one-based and page size is 1–100. The different filter compares rule scores and ordered finding codes. A matched source includes other models for comparison.

After completion, try these research routes on the same demo. Send requests with Content-Length. Label JSON is limited by the configured expanded byte ceiling.

```bash
curl -fsS -F file=@examples/synthetic-labels.json "$BASE/runs/$RUN/validation" -o validation.json
curl -fsS "$BASE/runs/$RUN/regression?baseline=$RUN&left=model_a&right=model_b" -o changes.json
```

See [the validation protocol](validation.md) for field semantics and [team setup](team.md) for local access keys.

## Review and report

For the first sample row in a fresh rules-only run, candidate B has two findings. Replace the revision below with the current row revision if it has changed.

```bash
curl -fsS -X PUT -H 'Content-Type: application/json' \
  -d '{"model":"model_b","revision":1,"review":{"decisions":{"0":"confirmed","1":"unsure"},"notes":"Check doctor omission.","correction":"I waited for two hours, the doctor did not arrive, and the nurse was helpful."}}' \
  "$BASE/runs/$RUN/rows/1/review"

curl -fsS "$BASE/runs/$RUN/export/xlsx" -o "report-$RUN.xlsx"
```

Decision keys are zero-based indices in the concatenated rules and suggestions array. Allowed values are confirmed, dismissed and unsure. Omitted keys return to unreviewed. Send the full review, including existing corrections, notes and missed items that should be kept. A blind write needs blind=true in the body and the stable alias as model. If a concurrent edit changes the row revision, reload and reconcile before resubmitting.

The API returns 403 for cross-origin requests, 404 for unknown runs, 409 for state conflicts, 413 for oversized uploads and 422 for invalid fields or datasets. Use a multipart client that supplies Content-Length. Configure Uvicorn with access logging off to keep searches out of access logs.
