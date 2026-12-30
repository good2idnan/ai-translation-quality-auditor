import { useState, useEffect } from "react";
import {
  ArrowRight,
  Download,
  FileSpreadsheet,
  FlaskConical,
  UploadCloud,
  X,
  ShieldCheck,
  Check,
  ChevronLeft,
  ChevronRight,
  Trash2,
} from "lucide-react";
import {
  API,
  Page,
  Run,
  Settings,
  Preview,
  request,
  label,
  error,
  date,
} from "./api";
import { JudgePicker, useJudgeChoice } from "./judge";
import { DomainPicker, savedDomain, Term, termError } from "./domain";

export function Welcome({ start }: { start: (demo: boolean) => void }) {
  return (
    <section className="panel welcome">
      <div className="art" aria-hidden="true">
        <div className="paper arabic" dir="rtl">
          موعدي الساعة <b>١٠:٣٠</b>
          <i />
          <i />
        </div>
        <div className="paper english">
          My appointment is at <b>10:30</b>
          <i />
          <i />
        </div>
        <span>
          <Check />
        </span>
      </div>
      <div className="kicker">ARABIC → ENGLISH</div>
      <h2>Start your first evaluation</h2>
      <p>
        Compare translations, check flagged passages and record your review. Try
        the synthetic dataset or bring your own file.
      </p>
      <div className="actions justify-center">
        <button className="primary" onClick={() => start(false)}>
          <UploadCloud />
          Upload dataset
        </button>
        <button onClick={() => start(true)}>
          <FlaskConical />
          Load demo
        </button>
      </div>
      <small className="flex items-center justify-center gap-2">
        <ShieldCheck />
        Files are processed locally
      </small>
    </section>
  );
}

export function NewEvaluation({
  cfg,
  demo,
  done,
  workspace,
}: {
  cfg: Settings;
  demo: boolean;
  done: (r: Run) => void;
  workspace: string;
}) {
  const [file, setFile] = useState<File>(),
    [preview, setPreview] = useState<Preview>(),
    [busy, setBusy] = useState(""),
    [err, setErr] = useState("");
  const [source, setSource] = useState(""),
    [id, setId] = useState(""),
    [reference, setReference] = useState(""),
    [models, setModels] = useState<string[]>([]);
  const [checks, setChecks] = useState<string[]>(
    JSON.parse(localStorage.checks || "null") || cfg.checks,
  );
  const judge = useJudgeChoice(workspace);
  const [preferred] = useState(() => savedDomain(cfg, workspace));
  const [domain, setDomain] = useState(demo ? "healthcare" : preferred);
  const [usingDemo, setUsingDemo] = useState(false);
  const [terms, setTerms] = useState<Term[]>([{ ar: "", en: "" }]);
  const terminology = checks.includes("terminology");
  const domainPicker = (
    <section className="panel pad">
      <DomainPicker
        cfg={cfg}
        domain={domain}
        disabled={!!busy}
        terminology={terminology}
        change={(value) => {
          setDomain(value);
          if (value === "custom" && !terminology)
            setChecks([...checks, "terminology"]);
          setErr("");
        }}
        editor={{ terms, update: setTerms }}
      />
    </section>
  );
  const picker = (
    <JudgePicker
      choice={judge}
      available={cfg.judge_picker}
      disabled={!!busy}
    />
  );
  async function load(input?: File) {
    setBusy("Validating dataset…");
    setErr("");
    setPreview(undefined);
    try {
      const f =
        input ||
        new File([await (await fetch(API + "/sample")).blob()], "sample.csv");
      const form = new FormData();
      form.set("file", f);
      const p = await request<Preview>("/preview", {
        method: "POST",
        body: form,
      });
      const match = (name: string) => (p.headers.includes(name) ? name : "");
      setFile(f);
      setUsingDemo(!input);
      if (!input) setDomain("healthcare");
      setSource(match("source_ar"));
      setId(match("id"));
      setReference(match("reference_en"));
      setModels(
        p.suggested
          .filter((m) => /^model[_ -]|^v\d+|^e4b$/i.test(m))
          .slice(0, cfg.limits.max_models),
      );
      setPreview(p);
    } catch (e) {
      setErr(error(e));
    } finally {
      setBusy("");
    }
  }
  useEffect(() => {
    if (demo) void load();
  }, []);
  const reserved = [source, id, reference],
    selected = models.filter((x) => !reserved.includes(x));
  const total = (preview?.count ?? 0) * selected.length;
  const invalidMapping =
    !selected.length ||
    !source ||
    new Set(reserved.filter(Boolean)).size !==
      reserved.filter(Boolean).length ||
    selected.length > cfg.limits.max_models;
  const invalid =
    invalidMapping ||
    (judge.active && !judge.selected) ||
    (domain === "custom" && (!terminology || !!termError(terms)));
  async function run() {
    if (!file || invalid) return;
    setBusy("Starting evaluation…");
    setErr("");
    try {
      const form = new FormData();
      form.set("file", file);
      form.set(
        "mapping",
        JSON.stringify({
          source,
          id: id || null,
          reference: reference || null,
          models: selected,
        }),
      );
      form.set("checks", checks.join(","));
      form.set("domain", domain);
      if (domain === "custom")
        form.set("custom_glossary", JSON.stringify(terms));
      form.set("judge", String(judge.active));
      if (judge.active) form.set("judge_model", judge.selected);
      done(await request<Run>("/runs", { method: "POST", body: form }));
    } catch (e) {
      setErr(error(e));
    } finally {
      setBusy("");
    }
  }
  function select(
    title: string,
    val: string,
    change: (v: string) => void,
    placeholder: string,
  ) {
    return (
      <label>
        {title}
        <select value={val} onChange={(e) => change(e.target.value)}>
          <option value="">{placeholder}</option>
          {preview?.headers.map((h) => <option key={h}>{h}</option>)}
        </select>
      </label>
    );
  }
  return (
    <div className="stack">
      {busy && <p role="status">{busy}</p>}
      {!preview && err && <p role="alert">{err}</p>}
      {!preview && !busy && (
        <section className="panel pad">
          <h2>Choose a dataset</h2>
          <p>
            Include the Arabic source and one English column per model.
            References and IDs are optional.
          </p>
          <label
            className="drop"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              if (e.dataTransfer.files.length)
                void load(e.dataTransfer.files[0]);
            }}
          >
            <UploadCloud />
            <strong>Drop a file here or browse files</strong>
            <span>
              CSV or XLSX · Up to {cfg.limits.max_bytes / 1048576} MB and{" "}
              {cfg.limits.max_rows.toLocaleString()} rows
            </span>
            <input
              type="file"
              accept=".csv,.xlsx"
              aria-label="Upload dataset"
              onChange={(e) => {
                if (e.target.files?.length) void load(e.target.files[0]);
              }}
            />
          </label>
          <div className="actions">
            <button onClick={() => load()}>
              <FlaskConical />
              Load demo
            </button>
            <a href={API + "/sample"} download>
              <Download />
              Sample CSV
            </a>
          </div>
        </section>
      )}
      {!preview && !busy && domainPicker}
      {!preview && !busy && picker}
      {preview && (
        <>
          <section className="panel pad stack">
            <div className="spread">
              <h2 className="flex items-center gap-2">
                <FileSpreadsheet />
                {file?.name}{" "}
                <small>
                  {preview.count} {preview.count === 1 ? "row" : "rows"}
                </small>
              </h2>
              <button
                onClick={() => {
                  setPreview(undefined);
                  if (usingDemo) setDomain(preferred);
                }}
              >
                <X />
                Change file
              </button>
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              {select("Arabic source", source, setSource, "Select a column")}
              {select("Row ID", id, setId, "Generate IDs")}
              {select(
                "English reference",
                reference,
                setReference,
                "No reference",
              )}
            </div>
            <fieldset>
              <legend>Model columns · {selected.length} selected</legend>
              <div className="actions">
                {preview.suggested
                  .filter((h) => !reserved.includes(h))
                  .map((h) => (
                    <label className="choice" key={h}>
                      <input
                        type="checkbox"
                        checked={models.includes(h)}
                        onChange={(e) =>
                          setModels(
                            e.target.checked
                              ? [...models, h]
                              : models.filter((m) => m !== h),
                          )
                        }
                      />
                      {h}
                    </label>
                  ))}
              </div>
            </fieldset>
            {invalidMapping && (
              <p>
                Choose distinct fields and 1–{cfg.limits.max_models} model
                columns.
              </p>
            )}
          </section>
          <section className="panel">
            <h2 className="pad">
              Preview{" "}
              <small>
                {preview.rows.length === 1
                  ? "1 row"
                  : `First ${preview.rows.length} rows`}
              </small>
            </h2>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {preview.headers.map((h) => (
                      <th key={h}>
                        {h}
                        {selected.includes(h) && " ✓"}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((row, i) => (
                    <tr key={i}>
                      {row.map((v, j) => (
                        <td
                          dir={preview.headers[j] === source ? "rtl" : "auto"}
                          key={j}
                        >
                          <div className="preview">{v || "—"}</div>
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          {domainPicker}
          <section className="panel pad stack">
            <Checks {...{ cfg, checks, setChecks }} />
            {picker}
            {err && <p role="alert">{err}</p>}
            <div className="spread">
              <p>
                {total} {total === 1 ? "translation" : "translations"} ·{" "}
                {judge.active
                  ? judge.selected || "Select an audit model"
                  : "Semantic checks off"}
              </p>
              <button
                className="primary"
                disabled={invalid || !!busy}
                onClick={run}
              >
                Run evaluation
                <ArrowRight />
              </button>
            </div>
          </section>
        </>
      )}
    </div>
  );
}

function Checks({
  cfg,
  checks,
  setChecks,
}: {
  cfg: Settings;
  checks: string[];
  setChecks: (c: string[]) => void;
}) {
  return (
    <fieldset>
      <legend>Evaluation methods</legend>
      <div className="actions">
        {cfg.checks.map((c) => (
          <label className="choice" key={c}>
            <input
              type="checkbox"
              checked={checks.includes(c)}
              disabled={c === "blank"}
              onChange={(e) =>
                setChecks(
                  e.target.checked
                    ? [...checks, c]
                    : checks.filter((k) => k !== c),
                )
              }
            />
            {label(c)}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
export function Preferences({
  cfg,
  workspace,
}: {
  cfg: Settings;
  workspace: string;
}) {
  const judge = useJudgeChoice(workspace, true);
  const [domain, setDomain] = useState(() => savedDomain(cfg, workspace));
  const [checks, setChecks] = useState<string[]>(
      JSON.parse(localStorage.checks || "null") || cfg.checks,
    ),
    [saved, setSaved] = useState(false);
  return (
    <div className="stack">
      <section className="panel pad stack">
        <h2>New evaluation defaults</h2>
        <DomainPicker
          cfg={cfg}
          domain={domain}
          change={(value) => {
            setDomain(value);
            setSaved(false);
          }}
          terminology={checks.includes("terminology")}
        />
        <Checks
          cfg={cfg}
          checks={checks}
          setChecks={(x) => {
            setChecks(x);
            setSaved(false);
          }}
        />
        <JudgePicker
          choice={judge}
          available={cfg.judge_picker}
          preferences
          changed={() => setSaved(false)}
        />
        <div className="actions">
          <button
            className="primary"
            onClick={() => {
              localStorage.checks = JSON.stringify(checks);
              localStorage.setItem("transaudit.domain." + workspace, domain);
              if (cfg.judge_picker) judge.save();
              setSaved(true);
            }}
          >
            Save defaults
          </button>
          {saved && <span role="status">Saved in this browser</span>}
        </div>
      </section>
      <section className="panel pad stack">
        <h2>Local configuration</h2>
        <a className="self-start" href="/docs" target="_blank" rel="noreferrer">
          API documentation
        </a>
        <p>
          Heuristic deductions per rule finding ·{" "}
          {Object.entries(cfg.weights)
            .map(([k, v]) => label(k) + " −" + v)
            .join(" / ")}
          . Blank translations score zero.
        </p>
        <p>
          Local judge · {cfg.judge_picker ? "Available by opt-in" : "Disabled"}{" "}
          · Edit the server environment to change limits or weights.
        </p>
        <div className="actions">
          {Object.entries(cfg.limits).map(([k, v]) => (
            <span className="choice" key={k}>
              {label(k)} · {v.toLocaleString()}
            </span>
          ))}
        </div>
      </section>
    </div>
  );
}
export function History({
  datasets,
  open,
  refresh,
}: {
  datasets: boolean;
  open: (r: Run) => void;
  refresh: () => void;
}) {
  const [data, setData] = useState<Page<Run>>(),
    [offset, setOffset] = useState(0),
    [err, setErr] = useState(""),
    [reload, setReload] = useState(0);
  useEffect(() => {
    request<Page<Run>>("/runs?limit=15&offset=" + offset)
      .then(setData)
      .catch((e) => setErr(error(e)));
  }, [offset, reload]);
  async function remove(r: Run) {
    if (
      !confirm(
        "Delete this evaluation, its stored rows and all review decisions?",
      )
    )
      return;
    try {
      await request("/runs/" + r.id + "?confirm=true", { method: "DELETE" });
      setOffset(0);
      setReload((x) => x + 1);
      refresh();
    } catch (e) {
      setErr(error(e));
    }
  }
  if (err) return <p role="alert">{err}</p>;
  if (!data) return <p>Loading evaluations…</p>;
  return (
    <section className="panel">
      <div className="pad">
        <h2>
          {datasets ? "Imported datasets" : "Saved evaluations"} · {data.total}
        </h2>
        {datasets && (
          <p>
            Each evaluation keeps a snapshot of the mapped rows. The uploaded
            file is discarded.
          </p>
        )}
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Dataset</th>
              <th>Created</th>
              <th>Rows</th>
              <th>{datasets ? "File SHA-256" : "Status"}</th>
              <th>Models</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {data.items.map((r) => (
              <tr key={r.id}>
                <td>
                  <button className="link" onClick={() => open(r)}>
                    {r.name}
                  </button>
                  <small className="block">{r.domain_label}</small>
                </td>
                <td>{date(r.created)}</td>
                <td>
                  {r.processed}/{r.total}
                </td>
                <td title={r.digest}>
                  {datasets ? r.digest.slice(0, 12) + "…" : label(r.status)}
                </td>
                <td>{r.models.join(", ")}</td>
                <td>
                  <button
                    aria-label="Delete evaluation"
                    disabled={r.status === "running" || r.status === "judging"}
                    onClick={() => remove(r)}
                  >
                    <Trash2 />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pager total={data.total} offset={offset} size={15} set={setOffset} />
    </section>
  );
}
export function Pager({
  total,
  offset,
  size,
  set,
}: {
  total: number;
  offset: number;
  size: number;
  set: (n: number) => void;
}) {
  return (
    <div className="spread pad">
      <small>
        {total ? offset + 1 : 0}–{Math.min(total, offset + size)} of {total}
      </small>
      <div className="actions">
        <button
          aria-label="Previous page"
          disabled={!offset}
          onClick={() => set(offset - size)}
        >
          <ChevronLeft />
        </button>
        <button
          aria-label="Next page"
          disabled={offset + size >= total}
          onClick={() => set(offset + size)}
        >
          <ChevronRight />
        </button>
      </div>
    </div>
  );
}
