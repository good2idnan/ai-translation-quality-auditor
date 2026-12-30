# Architecture

The unit of comparison is one immutable Arabic source paired with a candidate from each selected column. A blank is still a candidate. The engine accepts strings and returns data structures. It has no knowledge of HTTP, the ORM, React or Ollama.

```mermaid
flowchart TD
  UI["React workspace"] --> API["FastAPI v1"]
  API --> Parse["Validate and map"]
  CLI["transaudit CLI"] --> Parse
  Parse --> Audit["Audit service"]
  Audit --> Rules["Arabic–English rules"]
  Audit --> Metric["Reference metric"]
  Rules --> Rows["Originals and evidence"]
  Metric --> Rows
  Rows --> Store["SQLAlchemy store"]
  Store --> Judge["Optional local judge"]
  Judge --> Check["Validate schema and quotes"]
  Check --> Store
  UI --> Review["Review decisions"]
  Review --> API
  API --> Store
  Store --> Exports["CSV, JSON and Excel"]
```

## Boundaries

| Module | Responsibility |
| --- | --- |
| `config.py` | Load environment settings. Snapshot the effective configuration per run. |
| `ingestion.py` | Enforce byte, expansion, row and field limits. Validate mapping before saving a run. |
| `engine.py`, `quantities.py` | Detect rule evidence, deduplicate, calculate penalties and compute optional lexical overlap. |
| `service.py` | Prepare runs, commit batches, manage cancellation, mask identities and orchestrate semantic checks. |
| `judges.py` | Define the judge protocol and validate local Ollama responses. |
| `review.py` | Validate decisions and derive status and per-model counts. |
| `metrics.py`, `validation.py` | Accumulate corpus statistics, match revisions, sample candidates and score adjudicated labels. |
| `checkpoints.py` | Load optional trusted local CPU models on explicit CLI request. |
| `access.py`, `research_api.py` | Resolve sessions, enforce scoped roles and serve team tasks, validation and comparisons. |
| `operations.py` | Add offline comparison, account management, backup and retention CLI operations. |
| `store.py` | Own migrations, SQLAlchemy sessions, foreign keys and row revisions. |
| `api.py`, `cli.py`, `exports.py` | Adapt the same service to HTTP, terminal and downloadable reports. |

## Execution and recovery

```mermaid
stateDiagram-v2
  [*] --> running
  running --> complete: Rules only
  running --> judging: Rules saved
  judging --> complete: Suggestions recorded
  running --> cancelled: Stop requested
  judging --> cancelled: Stop requested or restart
  running --> interrupted: Process restart
  running --> failed: Processing error
  judging --> failed: Storage error
```

Run a single Uvicorn worker. One active job runs in a background task. The CLI uses a temporary SQLite database and disposes of it after export. The dashboard uses persistent SQLite by default. Each batch commits the new rows together with the processed count. The judge then updates one source row per transaction. A provider failure is recorded per candidate. Stop requests are cooperative and can wait for the in-flight request to finish. Interrupted rule jobs can be deleted and rerun. No automatic resume is attempted.

## Data and resource limits

- The `runs` table stores UUID, UTC creation time, file name and SHA-256, rules, weights, glossary, selected columns, model aliases, progress and aggregate counts.
- The `records` primary key is the run plus the source position. Its JSON payload contains the source, reference, original ID, candidates, flags, suggestions and latest human decisions. A version column guards against stale writes. Single-process locking serializes review count updates. A confirmed delete cascades to the associated records. This is a current-state store, without a history of every edit.
- Uploads have a hard configured input limit and are processed locally. CSV parsing and read-only workbook iteration retain the bounded set of validated rows for ID validation and execution. Memory scales with validated text and workbook metadata. The raw file is discarded. Unfiltered pagination queries only the requested page. Filters and custom sorting scan rows in batches and keep matching keys. Large filtered searches can take longer.
- Schema migrations run in order on startup and record each version in `transaudit_versions`. Back up the database with the service stopped before upgrading. To extend a schema, append a migration, test an old fixture and a fresh database, and keep existing migrations compatible.
- SQLite uses foreign-key enforcement. The SQLAlchemy URL can target a local PostgreSQL instance with the optional driver. PostgreSQL integration and concurrency have not been validated. Do not use a remote database for private data.

## Panel decisions and validation

```mermaid
flowchart TD
  Run["Completed evaluation"] --> Assignment["Fixed team assignment"]
  Assignment --> First["Blind reviewer 1"]
  Assignment --> Second["Blind reviewer 2"]
  First --> Match{"Ratings agree?"}
  Second --> Match
  Match -->|Yes| Final["Resolved labels"]
  Match -->|No| Third["Adjudication"]
  Third --> Final
  File["External label file"] --> Verify["Check cohort and candidate hashes"]
  Final --> Verify
  Verify --> Dev["Development groups"]
  Verify --> Test["Held-out groups"]
  Dev --> Cutoff["Exploratory threshold"]
  Test --> Assess["Held-out report"]
  Cutoff --> Assess
```

Migration 3 adds a workspace column with the reserved default `local`, a workspace history index, assignments, votes and activity. Single-user history remains separate when team mode is enabled. The API derives membership from a local session. Manager requests may access only their workspace. Reviewers additionally need an assignment and adjudicators need an unresolved disagreement. A unique key on run, position, model and reviewer prevents duplicate submissions. Activity entries retain metadata after run deletion. Team sessions and the active job registry belong to one application process.

The panel is independent of manager corrections. Scores are evaluated against resolved decisions only. No reference text or gold labels enter heuristic scoring. The validation and paired comparison endpoints load bounded completed reports in memory. Adjust limits for long text and use the CLI for resource-heavy optional checkpoints. See [evaluation conventions](docs/validation.md) and [operator guidance](docs/team.md).

## Extension points

Inject another reference metric implementing `ReferenceMetric`, provide a `Judge` implementation to the audit service, or add a language-specific rules engine that emits the same finding schema. Give every detector and metric an explicit version and coverage denominator. Adding another language also requires its own mapping labels, tokenizer, locale rules, fixtures and bilingual validation. The current UI targets Arabic to English only.
