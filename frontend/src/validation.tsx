import { useState, useEffect } from "react";
import {
  ArrowRight,
  Download,
  GitCompareArrows,
  FileCheck2,
  Users,
  RefreshCw,
} from "lucide-react";
import { Run, Page, API, request, date, error, label } from "./api";
import { Member } from "./team";
type Stats = {
  precision: number | null;
  recall: number | null;
  f1: number | null;
  fp: number;
  fn: number;
  tp: number;
  tn: number;
  precision_ci95: number[] | null;
  recall_ci95: number[] | null;
};
type Assessment = {
  n: number;
  overall: Stats;
  categories: Record<string, Stats>;
  critical_misses: { id: string; model: string; category: string }[];
};
type Split = {
  n: number;
  groups: number;
  flagged: number;
  methods: Record<string, Assessment>;
};
type Results = {
  resolved: number;
  total: number;
  sampled: number;
  agreement: { pairs: number; kappa: number | null; disagreements: number };
  unresolved: { id: string; model: string }[];
  development: Split;
  held_out: Split;
  calibration: null | {
    at_or_below: number;
    development: Stats;
    held_out: Stats | null;
  };
};
type Trend = {
  cohort: string;
  mean_delta: number;
  approximate_ci95: number[] | null;
  rows: number;
  improved: number;
  regressed: number;
  tied: number;
  new_critical: number;
  resolved_critical: number;
  metric_deltas: Record<string, number | null>;
  reference_pairs: number | null;
  bootstrap?: {
    source_groups: number;
    resamples: number;
    ci95: Record<string, [number, number]> | null;
  };
  changes: { id: string; delta: number; added: string[]; removed: string[] }[];
};
type Panel = {
  first: string;
  second: string;
  adjudicator: string;
  total: number;
  first_done: number;
  second_done: number;
  unresolved: number;
  adjudicated: number;
};
const pct = (v: number | null) =>
  v == null ? "—" : (v * 100).toFixed(1) + "%";
function download(result: unknown, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }),
  );
  a.download = name + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
function measure(v: number | null, ci: number[] | null) {
  return (
    <>
      {pct(v)}
      {ci && (
        <small className="block">
          {pct(ci[0])} – {pct(ci[1])}
        </small>
      )}
    </>
  );
}
function AssessmentView({ data }: { data: Results }) {
  const [split, setSplit] = useState<"development" | "held_out">(
    data.held_out.n ? "held_out" : "development",
  );
  const [method, setMethod] = useState("rules");
  const report = data[split],
    m = report.methods[method];
  const cal = data.calibration;
  const names: Record<string, string> = {
    rules: "Rules",
    judge: "Judge alone",
    combined: "Rules + available judge",
    rules_on_judged: "Rules on judged rows",
    combined_on_judged: "Combined on judged rows",
    reviewed: "Human-assisted review",
    rules_on_reviewed: "Rules on reviewed rows",
    combined_on_reviewed: "Combined on reviewed rows",
  };
  return (
    <div className="stack">
      <div className="stats">
        {[
          ["Resolved", data.resolved + " / " + data.total],
          ["Reviewer pairs", data.agreement.pairs],
          ["Cohen’s κ", data.agreement.kappa ?? "—"],
          ["Needs adjudication", data.unresolved.length],
        ].map(([name, count]) => (
          <div className="panel stat flex" key={name}>
            <small>{name}</small>
            <b>{count}</b>
          </div>
        ))}
      </div>
      <section className="panel">
        <div className="spread pad">
          <h2>Validation by category</h2>
          <div className="actions">
            <select
              aria-label="Evaluation split"
              value={split}
              onChange={(e) => setSplit(e.target.value as typeof split)}
            >
              <option value="held_out">Held-out sources</option>
              <option value="development">Development sources</option>
            </select>
            <select
              aria-label="Prediction method"
              value={method}
              onChange={(e) => setMethod(e.target.value)}
            >
              {Object.keys(report.methods).map((k) => (
                <option key={k} value={k}>
                  {names[k]} · {report.methods[k].n}
                </option>
              ))}
            </select>
          </div>
        </div>
        <p className="px-6 pb-4">
          {m.n} evaluated / {report.n} resolved candidates · {report.groups}{" "}
          source groups · {report.flagged} rule-flagged ·{" "}
          {m.critical_misses.length} missed critical issues
        </p>
        {m.n > 0 ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Category</th>
                  <th>Precision · 95% CI</th>
                  <th>Recall · 95% CI</th>
                  <th>F1</th>
                  <th>True positives</th>
                  <th>False positives</th>
                  <th>Missed</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries({
                  "Any error": m.overall,
                  ...m.categories,
                }).map(([name, s]) => (
                  <tr key={name}>
                    <td>
                      <strong>{name}</strong>
                    </td>
                    <td>{measure(s.precision, s.precision_ci95)}</td>
                    <td>{measure(s.recall, s.recall_ci95)}</td>
                    <td>{pct(s.f1)}</td>
                    <td>{s.tp}</td>
                    <td>{s.fp}</td>
                    <td>{s.fn}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="pad">
            No eligible pairs for this split and method. Check label or judge
            coverage.
          </p>
        )}
        {m.critical_misses.length > 0 && (
          <details className="pad">
            <summary>
              Missed critical issues · {m.critical_misses.length}
            </summary>
            <div className="max-h-56 overflow-auto">
              {m.critical_misses.map((item) => (
                <p key={JSON.stringify(item)}>
                  {item.id} · {item.model} · {item.category}
                </p>
              ))}
            </div>
          </details>
        )}
        <p className="note">
          Dashes indicate an undefined rate. Wilson intervals are approximate
          and ignore source clustering. Agreement measures error presence before
          adjudication.
        </p>
      </section>
      <section className="panel pad stack">
        <h2>Screening threshold</h2>
        {cal ? (
          <>
            <p>
              Exploratory cutoff · score ≤ <strong>{cal.at_or_below}</strong>.
              Development F1 {pct(cal.development.f1)} · Held-out F1{" "}
              {pct(cal.held_out?.f1 ?? null)}.
            </p>
            <p>
              This exploratory cutoff maximizes development F1. It does not
              change scoring or release settings.
            </p>
          </>
        ) : (
          <p>
            Calibration requires both clean and erroneous development examples.
          </p>
        )}
        <div>
          <button onClick={() => download(data, "validation")}>
            <Download />
            Validation JSON
          </button>
        </div>
      </section>
    </div>
  );
}
function Assign({ run, score }: { run: Run; score: () => void }) {
  const [members, setMembers] = useState<Member[]>([]),
    [panel, setPanel] = useState<Panel | null>(),
    [err, setErr] = useState("");
  const path = "/runs/" + run.id + "/panel";
  async function refresh() {
    try {
      setErr("");
      setPanel(await request<Panel | null>(path));
      setMembers(await request<Member[]>("/team/members"));
    } catch (e) {
      setErr(error(e));
    }
  }
  useEffect(() => {
    void refresh();
  }, [run.id]);
  return (
    <section className="panel pad stack">
      <div className="spread">
        <h2>Independent review panel</h2>
        <button onClick={refresh}>
          <RefreshCw />
          Refresh
        </button>
      </div>
      {panel ? (
        <>
          <p>
            {panel.first} · {panel.first_done}/{panel.total} submitted &nbsp;{" "}
            {panel.second} · {panel.second_done}/{panel.total} submitted
          </p>
          <p>
            {panel.adjudicator} · {panel.adjudicated} resolved ·{" "}
            {panel.unresolved} awaiting adjudication
          </p>
          <div className="actions">
            <button onClick={score}>Evaluate panel decisions</button>
            <a href={API + "/runs/" + run.id + "/labels?panel=true"} download>
              <Download />
              Panel labels
            </a>
          </div>
        </>
      ) : (
        panel === null && (
          <form
            className="stack"
            onSubmit={async (e) => {
              e.preventDefault();
              const body = Object.fromEntries(new FormData(e.currentTarget));
              try {
                await request(path, {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify(body),
                });
                await refresh();
              } catch (e) {
                setErr(error(e));
              }
            }}
          >
            <p>
              Assign all candidates to two reviewers. The adjudicator resolves
              disagreements. Assignments are fixed for this evaluation.
            </p>
            <div className="grid gap-4 sm:grid-cols-3">
              {["first", "second", "adjudicator"].map((key, i) => (
                <label key={key}>
                  {i === 2 ? "Adjudicator" : label(key) + " reviewer"}
                  <select name={key} required defaultValue="">
                    <option disabled value="">
                      Select member
                    </option>
                    {members
                      .filter(
                        (m) =>
                          m.role === (i === 2 ? "adjudicator" : "reviewer"),
                      )
                      .map((m) => (
                        <option key={m.name}>{m.name}</option>
                      ))}
                  </select>
                </label>
              ))}
            </div>
            <div>
              <button type="submit">
                <Users />
                Assign reviewers
              </button>
            </div>
          </form>
        )
      )}
      {err && <p role="alert">{err}</p>}
    </section>
  );
}
export function Validation({ run, team }: { run: Run; team: boolean }) {
  const [data, set] = useState<Results>(),
    [err, setErr] = useState(""),
    [busy, setBusy] = useState(false),
    [file, setFile] = useState<File>(),
    [size, setSize] = useState("");
  const path = "/runs/" + run.id;
  async function score(f?: File) {
    setBusy(true);
    setErr("");
    set(undefined);
    try {
      const form = new FormData();
      if (f) form.append("file", f);
      set(
        await request<Results>(path + "/validation", {
          method: "POST",
          body: f ? form : undefined,
        }),
      );
    } catch (e) {
      setErr(error(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack">
      {team && <Assign run={run} score={() => score()} />}
      <section className="panel pad stack">
        <div className="spread">
          <h2>External review labels</h2>
          <a
            href={
              API +
              path +
              "/labels" +
              (size ? "?per_stratum=" + encodeURIComponent(size) : "")
            }
            download
          >
            <Download />
            Download label template
          </a>
        </div>
        <p>
          Label both flagged and unflagged candidates. Use matching IDs, model
          names and text hashes. Give paraphrases the same group. Submit two
          independent decisions and resolve disagreements before scoring.
        </p>
        <div className="actions">
          <label>
            Sample per stratum
            <input
              type="number"
              min="1"
              max="5000"
              placeholder="All candidates"
              value={size}
              onChange={(e) => setSize(e.target.value)}
            />
          </label>
          <label>
            Completed labels
            <input
              type="file"
              accept=".json"
              onChange={(e) => setFile(e.target.files?.[0])}
            />
          </label>
          <button
            className="primary self-end"
            disabled={busy || !file}
            onClick={() => score(file)}
          >
            <FileCheck2 />
            Validate labels
          </button>
        </div>
        <small>
          For the three-model demo, use the{" "}
          <a className="underline" href={API + "/sample/labels"} download>
            synthetic labels
          </a>
          . Scripted labels test the workflow only.
        </small>
      </section>
      {busy && (
        <p role="status">Validating candidate hashes and scoring labels…</p>
      )}
      {err && <p role="alert">{err}</p>}
      {data && <AssessmentView data={data} />}
    </div>
  );
}
export function Regressions({ run }: { run: Run }) {
  const [runs, setRuns] = useState<Run[]>([run]),
    [bootstrap, setBootstrap] = useState(false),
    [baseline, choose] = useState(run.id),
    [left, setLeft] = useState(run.models[0]),
    [right, setRight] = useState(run.models[1] || run.models[0]);
  const [errorText, setErr] = useState(""),
    [busy, setBusy] = useState(false),
    [result, set] = useState<Trend>(),
    [more, setMore] = useState(true),
    [offset, setOffset] = useState(0);
  async function history() {
    try {
      const d = await request<Page<Run>>("/runs?limit=50&offset=" + offset);
      setOffset(offset + d.items.length);
      setMore(offset + d.items.length < d.total);
      setRuns((prev) => [
        ...prev,
        ...d.items.filter(
          (x) => x.status === "complete" && !prev.some((y) => y.id === x.id),
        ),
      ]);
    } catch (e) {
      setErr(error(e));
    }
  }
  useEffect(() => {
    void history();
  }, [run.id]);
  const old = runs.find((r) => r.id === baseline) || run;
  async function compare() {
    setBusy(true);
    setErr("");
    set(undefined);
    try {
      set(
        await request<Trend>(
          "/runs/" +
            run.id +
            "/regression?" +
            new URLSearchParams({
              baseline,
              left,
              right,
              bootstrap: String(bootstrap),
            }),
        ),
      );
    } catch (e) {
      setErr(error(e));
    } finally {
      setBusy(false);
    }
  }
  const field = (
    title: string,
    items: string[],
    value: string,
    change: (x: string) => void,
  ) => (
    <label>
      {title}
      <select
        value={value}
        disabled={busy}
        onChange={(e) => {
          set(undefined);
          change(e.target.value);
        }}
      >
        {items.map((m) => (
          <option key={m}>{m}</option>
        ))}
      </select>
    </label>
  );
  return (
    <div className="stack">
      <section className="panel pad stack">
        <div className="spread">
          <h2>Paired revision comparison</h2>
          {more && <button onClick={history}>More evaluations</button>}
        </div>
        <p>
          Match by source ID across completed runs. Sources, references, domain,
          glossary, weights and rule versions must agree.
        </p>
        <label>
          Baseline evaluation
          <select
            value={baseline}
            disabled={busy}
            onChange={(e) => {
              choose(e.target.value);
              setLeft(runs.find((r) => r.id === e.target.value)!.models[0]);
              set(undefined);
            }}
          >
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name} · {date(r.created)} · {r.id.slice(0, 8)}
              </option>
            ))}
          </select>
        </label>
        <div className="grid sm:grid-cols-[1fr_auto_1fr_auto] gap-4 items-end">
          {field("Baseline model", old.models, left, setLeft)}
          <ArrowRight className="mb-3" />
          {field("Current model", run.models, right, setRight)}
          <button
            className="primary"
            disabled={busy || (baseline === run.id && left === right)}
            onClick={compare}
          >
            <GitCompareArrows />
            Compare revisions
          </button>
        </div>
        <label className="choice self-start">
          <input
            type="checkbox"
            checked={bootstrap}
            disabled={busy}
            onChange={(e) => {
              setBootstrap(e.target.checked);
              set(undefined);
            }}
          />
          Estimate 95% intervals for reference metrics
        </label>
        {run.models.length === 1 && baseline === run.id && (
          <small>
            Open another evaluation of this dataset to compare single-model
            revisions.
          </small>
        )}
        {errorText && <p role="alert">{errorText}</p>}
      </section>
      {busy && (
        <p role="status">
          {bootstrap
            ? "Comparing revisions with 1,000 paired resamples. Large datasets may take a moment."
            : "Checking cohort and method compatibility."}
        </p>
      )}
      {result && (
        <>
          <section className="panel pad stack">
            <div className="spread">
              <h2>{result.rows} matched translations</h2>
              <button onClick={() => download(result, "regression")}>
                <Download />
                Regression JSON
              </button>
            </div>
            <div className="changebar" aria-label="Score changes">
              {[result.improved, result.tied, result.regressed].map((v, i) => (
                <div
                  key={i}
                  style={{
                    width: (100 * v) / result.rows + "%",
                    background: ["#10a891", "#95a2bc", "#df566f"][i],
                  }}
                />
              ))}
            </div>
            <div className="spread">
              <strong>{result.improved} improved</strong>
              <strong>{result.tied} tied</strong>
              <strong className="danger">{result.regressed} regressed</strong>
            </div>
            <p>
              Mean heuristic change <b>{result.mean_delta}</b> · Approximate 95%
              interval {result.approximate_ci95?.join(" to ") ?? "unavailable"}{" "}
              · {result.new_critical} newly critical ·{" "}
              {result.resolved_critical} no longer critical
            </p>
            <div className="scroll">
              <table aria-label="Reference metric changes">
                <thead>
                  <tr>
                    <th>Reference metric</th>
                    <th>Current minus baseline</th>
                    {result.bootstrap && <th>95% interval</th>}
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(result.metric_deltas).map(([k, v]) => (
                    <tr key={k}>
                      <td>
                        {k === "chrf"
                          ? "chrF2"
                          : k === "bleu"
                            ? "BLEU"
                            : "Token F1"}
                      </td>
                      <td>{v ?? "Unavailable"}</td>
                      {result.bootstrap && (
                        <td>
                          {result.bootstrap.ci95?.[k].join(" to ") ??
                            "Unavailable"}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {result.bootstrap && (
              <small>
                {result.bootstrap.ci95
                  ? `${result.reference_pairs} reference pairs in ${result.bootstrap.source_groups} source groups. Intervals use ${result.bootstrap.resamples.toLocaleString("en-US")} paired bootstrap samples.`
                  : "Intervals require at least two distinct source groups with scored references."}
              </small>
            )}
            <small className="break-all">Frozen cohort · {result.cohort}</small>
          </section>
          <section className="panel">
            <h2 className="pad">Changed findings · {result.changes.length}</h2>
            <div className="scroll max-h-96">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Score Δ</th>
                    <th>Added</th>
                    <th>Removed</th>
                  </tr>
                </thead>
                <tbody>
                  {result.changes.map((x) => (
                    <tr key={x.id}>
                      <td>{x.id}</td>
                      <td className={x.delta < 0 ? "danger" : ""}>{x.delta}</td>
                      <td>{x.added.map(label).join(", ") || "—"}</td>
                      <td>{x.removed.map(label).join(", ") || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
