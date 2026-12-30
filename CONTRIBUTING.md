# Contributing

Follow the [local setup guide](docs/usage.md) and activate the virtual environment. Install the development tools from the repository root.

```sh
python -m pip install -c constraints.txt -e ".[dev]"
npm --prefix frontend ci
cd frontend
npx playwright install chromium
cd ..
```

If you already have Chrome, set the environment variable `CHROME_CHANNEL=chrome` and skip the Chromium download. For frontend development, run `npm --prefix frontend run dev` alongside Uvicorn. See the [architecture overview](ARCHITECTURE.md) for the project layout.

Use invented bilingual fixtures only. Do not commit real reviews, production feedback, internal endpoints, model weights, credentials, local databases or exports.

1. Describe the behavior in a regression test. For a new detector include both a failure case and a valid paraphrase. Include Saudi Arabic or Modern Standard Arabic where relevant.
2. Keep detectors independent of storage and providers. Reference original evidence precisely, keep unknown evidence null and document the risks of false alarms. Review version and weight changes explicitly.
3. Extend schemas with a forward migration. Check existing saved runs as well as new runs. Keep stable blind aliases, immutable model output and separate human decisions.
4. Run the following checks from the repository root.

```bash
ruff check backend tests examples scripts
ruff format --check backend tests examples scripts
python -m pytest -q
npm --prefix frontend run build
npm --prefix frontend run e2e
npm --prefix frontend run e2e:team
docker compose config --quiet
```

Each browser suite starts a temporary server on port 18723 with a separate database. Check right-to-left passages, keyboard navigation, narrow layouts, both color modes and error states. Include reproduction steps, test outputs, relevant limitations and screenshots with synthetic data in a proposed change.

For fixture updates, edit `examples/build_samples.py` and run it to regenerate both sample formats. It replaces the two tracked examples. Keep regression gold annotations in tests. Regenerate and recheck the separate scripted label example if source or target text changes. Never load validation labels as rule features. Update the rules guide and changelog for changes in scoring behavior.

Run `python scripts/benchmark.py --rows 5000 --cpus 2` to check synthetic throughput and memory. Record the platform, workload, effective CPU affinity and included stages.

The optional PostgreSQL test uses `TRANSAUDIT_TEST_POSTGRES_URL` with the `postgresql+psycopg` driver and the `postgres` extra installed. Use a disposable local database with schema creation privileges. The test creates and drops only a randomly named test schema. It skips when the URL is missing. The CI service exercises the migration and concurrent review paths separately from the default SQLite suite.
