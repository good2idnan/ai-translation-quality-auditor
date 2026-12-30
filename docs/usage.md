# Setup and usage

Run commands from the project root. The [README](../README.md) covers the shortest path to a first audit.

## Local installation

Use Python 3.11 or later, Node.js 24, and npm. The Python package installs in editable mode so it can find the bundled examples and web assets. Keep the checkout in place.

### Windows PowerShell

These commands work without activating a virtual environment or changing the PowerShell execution policy.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c constraints.txt -e .
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m uvicorn transaudit.api:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

For later launches, repeat the last command or use `.\start.ps1` if scripts are enabled. To use a different port, run `.\start.ps1 -Port 18726` and open [the dashboard on port 18726](http://127.0.0.1:18726). Use `.\.venv\Scripts\transaudit.exe` in place of `transaudit` when running CLI commands without activation.

### macOS and Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -c constraints.txt -e .
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn transaudit.api:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

FastAPI serves the built interface from `frontend/dist`. Use a single server process per database. The server tracks running jobs and coordinates review updates in memory.

### Docker

With Docker Engine or Docker Desktop running Linux containers and a recent Compose v2 that supports optional environment files, run the following command.

```sh
docker compose up --build
```

The initial build needs access to image and package registries. Open the [dashboard](http://127.0.0.1:8000), [API reference](http://127.0.0.1:8000/docs), or [health check](http://127.0.0.1:8000/health). Press Ctrl+C and run `docker compose down` to stop. The `audits` volume retains the database at `/app/data/transaudit.db`. Removing that volume deletes the stored evaluations.

The Compose configuration passed validation. The image build and startup still need [verification](verification.md). Use the native installation for Ollama because the container has its own loopback interface.

## Input files

Use the [CSV](../examples/sample.csv) or [Excel workbook](../examples/sample.xlsx) as a template. CSV files must be UTF-8 and may include a byte order mark. Quote fields containing commas or line breaks. For XLSX, the auditor reads the first worksheet. Store formatted identifiers, dates, and numbers as text to preserve their appearance.

| Field | Use |
| --- | --- |
| `source_ar` | Required Arabic source for each row |
| `model_a`, `model_b`, … | One or more English translation columns |
| `reference_en` | Optional reference, which may be blank on individual rows |
| `id` | Optional unique identifier. If absent, the auditor generates sequential IDs. |

Map other column names in the preview. Keep notes, metadata, and reviewer labels out of the translation columns. The importer skips empty rows and rejects blank or duplicate headers, duplicate IDs, blank sources, formulas, and macros.

Default limits are 10 MiB per upload, 50 MiB per expanded workbook, 5,000 nonblank rows, 10 translation columns, 128 total columns, and 10,000 characters per field. See **Settings** for the active limits.

## Glossaries and domains

Choose **Settings → Default domain → Save defaults** to remember a built-in domain in this browser. **Load demo** always starts with Healthcare. To see the glossary used for a previous evaluation, open **Reports → Methods and coverage**.

The Arabic word العملية can refer to surgery or a financial transaction. Healthcare flags “the transaction” as a possible missing surgical term. Finance skips this medical check. The built-in glossaries cover a small set of terms. Test them on representative text before using scores to compare systems.

For a project-specific vocabulary, choose **Custom glossary**. Enter one Arabic term per row and separate English alternatives with `|`. The first alternative becomes the suggested wording. You can enter up to 50 terms with 80 characters per field. Custom terms replace the built-in glossary for this evaluation. They are saved with the run and in the JSON and Excel reports.

For CLI use, save this UTF-8 example as `terms.json` and pass `--domain custom --glossary terms.json` to `transaudit compare`.

```json
[{"ar":"شحنة","en":"shipment | consignment"}]
```

To change the server's Healthcare glossary, edit [glossary.json](../backend/transaudit/glossary.json) and restart the service. See the [rules guide](rules.md) for the matching logic.

## Optional Ollama review

Start Ollama on the same computer with cloud features disabled. Use a trusted local text model that you have already installed. The app does not download weights. On Windows, `.\start.ps1 -OllamaCpu` starts the auditor and a temporary CPU-only Ollama process on a separate local port. Stop the existing auditor first. The launcher checks the configured model folder and falls back to the current user's default folder if needed.

1. In **New evaluation**, enable **Include local Ollama judge**. Select an installed model under **Audit model**. The English translations still come from **Model columns** in the dataset.
2. Start with a small synthetic file. Each nonblank translation makes a separate request to the local model. Check **Reports → Methods and coverage** for completions and failures.
3. If the list is empty, run `ollama list`, check the model directory, and choose **Refresh models**. Turn off the judge to continue with rules alone.
4. To save a preference for this workspace, use **Settings → Find models → Preferred audit model → Save defaults**. The judge starts unchecked for every run.

Single-user selection works without an environment file. To enable team selection or configure the CLI's `--judge` flag, copy [the environment template](../.env.example) to `.env`, set the following values, and restart the service. Replace the example tag with an installed model.

```dotenv
TRANSAUDIT_JUDGE_ENABLED=true
TRANSAUDIT_JUDGE_URL=http://127.0.0.1:11434
TRANSAUDIT_JUDGE_MODEL=gemma3:1b
TRANSAUDIT_JUDGE_TIMEOUT=45
```

An explicit `TRANSAUDIT_JUDGE_ENABLED=false` disables model selection. The client accepts HTTP on the literal address `127.0.0.1` with a port, disables redirects and environment proxies, and checks returned quotes against the supplied text. A valid quote can still support an incorrect interpretation. See [observed model errors](verification.md#local-judge).

## CLI examples

Preview the first five mapped rows in a private terminal before processing a file with custom column names.

```sh
transaudit compare --dataset feedback.xlsx --source arabic --id case_id --reference english_gold --models v1 v2 --domain general --preview
transaudit compare --dataset feedback.xlsx --source arabic --id case_id --reference english_gold --models v1 v2 --domain general --out results-general
```

Use `--reference -` to ignore a reference column, `--id -` to generate IDs, or `--checks blank quantities polarity terminology` to select methods. Blank detection is mandatory. CLI evaluations use a temporary database and are separate from browser history.

| Output | Contents |
| --- | --- |
| `summary.json` | Per-model counts, settings, coverage, and file digest |
| `findings.csv` | One row per finding, plus a row for each translation with no findings. Count distinct row and model pairs when counting translations. |
| `report.json` | Original text, translations, evidence, and review decisions |
| `report.xlsx` | Summary, translations, findings, reviews, and settings |

CSV and Excel exports escape leading spreadsheet formula markers. JSON preserves the original strings.

After running the [README demo command](../README.md#command-line), use the bundled labels to exercise validation or compare the two example columns with paired intervals.

```sh
transaudit validate --report results/report.json --labels examples/synthetic-labels.json --out validation.json
transaudit regress --baseline results/report.json --report results/report.json --left model_a --right model_b --bootstrap --out changes.json
```

The demo labels are scripted. Use [independent annotations](validation.md) to evaluate performance on a new dataset.

## Storage and access

The native server stores runs and reviews in `data/transaudit.db` by default. Stop the server before backing up the database. Keep the database, reports, and private configuration out of version control. The app does not encrypt database contents at rest.

Single-user mode has no login. Keep the service bound to localhost. [Team mode](team.md) uses access keys and limits access by workspace. Blind review hides names in the review interface. Manager exports reveal identities, and the text may identify the model. Use synthetic or authorized, nonsensitive material. Keep patient records and confidential company data out of the application.
