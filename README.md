# AI Translation Quality Auditor

Review English translations of Arabic text side by side. Upload a CSV or Excel file, inspect flagged passages, and save corrections or reviewer decisions. You supply the translations. The auditor checks them locally.

## What the rules catch

This example comes from the first row of the [sample dataset](examples/sample.csv).

> انتظرت ساعتين ولم يحضر الطبيب وكانت الممرضة متعاونة

The reference translation is “I waited for two hours, the doctor did not arrive, and the nurse was helpful.”

| Translation | Findings | Score |
| --- | --- | ---: |
| I waited for one hour, and the nurse was helpful. | The wait changed from two hours to one. The translation omits the doctor. | 45 |
| I waited for two hours, the doctor did not arrive, and the nurse was helpful. The hospital was very clean. | No rule flagged the added sentence. | 100 |

**A score of 100 means that no selected rule raised a flag.** The Arabic says nothing about cleanliness. Reviewers should check for additions even when a translation scores 100.

## Try the demo

Install Python 3.11 or later and Node.js 24. From the project root, create a virtual environment. Use `python3` if your system uses that command for Python.

```sh
python -m venv .venv
```

Activate the environment with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` on macOS and Linux. Install the package, build the interface, and start the server.

```sh
python -m pip install -c constraints.txt -e .
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn transaudit.api:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

Open the [dashboard](http://127.0.0.1:8000), choose **Load demo**, then **Run evaluation**. Open **Translation comparison** to inspect the first row. The demo uses 52 synthetic examples and three translation columns. It runs on a CPU without a model or API key.

See the [setup guide](docs/usage.md) for Windows commands without activation, Docker, and local Ollama models.

## Check your own translations

Choose **New evaluation** and upload a UTF-8 CSV or XLSX file. Each row needs an Arabic source and at least one English translation. IDs and reference translations are optional.

| id | source_ar | model_a | model_b |
| --- | --- | --- | --- |
| 1 | دفعت ١٢٥ ريال | I paid 125 SAR. | I paid 12 SAR. |

1. Match your columns to the source, translations, and optional reference. Choose an **Evaluation domain** and expand **View glossary**.
2. Run the checks and open **Human review** to confirm or dismiss flags, add missed errors, and record corrections. **Blind review** hides model names.
3. Export the results from **Reports** as CSV, Excel, or JSON.

New uploads use **General**. Other options include Healthcare, Finance, Legal, E-commerce, Hospitality, Government, and a custom glossary. The domain sets the terminology checks and the focus of the optional Ollama review.

## Command line

After installing the Python package, run the same demo without the web interface.

```sh
transaudit compare --dataset examples/sample.csv --models model_a model_b model_c --domain healthcare --out results
```

Open `results/report.xlsx` for the review tables or `results/report.json` for the full record. Choose a new output directory for each run. The CLI and API default to Healthcare for compatibility with earlier versions.

## Data and review

The default web app stores source text, translations, and reviews in `data/transaudit.db`. Reports also contain the original text. Single-user mode has no login. Keep it on localhost and use synthetic or authorized, nonsensitive data.

The rules check for missing translations, changed numbers or units, negation, missing terms, repeated phrases, and untranslated Arabic. See the [scoring guide](docs/rules.md) for limitations. With a reference translation, you can also compare BLEU, chrF2, and token F1. Reference metrics, reviewer decisions, and optional Ollama suggestions are reported separately from the rule score.

[API](docs/api.md) · [Validation and regression tests](docs/validation.md) · [Team review](docs/team.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
