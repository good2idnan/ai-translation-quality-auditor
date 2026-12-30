import { useState, useEffect } from "react";
import {
  Check,
  Eye,
  EyeOff,
  Plus,
  Save,
  Search,
  Trash2,
  ChevronDown,
} from "lucide-react";
import {
  Run,
  Page,
  Row,
  Candidate,
  Review,
  error,
  label,
  request,
} from "./api";
import { Pager } from "./setup";

type EditorProps = {
  r: Row;
  c: Candidate;
  run: Run;
  blind: boolean;
  save: () => void;
};
const missedTypes = [
  "Omission",
  "Unsupported addition",
  "Mistranslation",
  "Polarity",
  "Terminology",
  "Other",
];
const grades = ["critical", "major", "minor"];

function Editor({ r, c, run, blind, save }: EditorProps) {
  const [v, set] = useState<Review>({
    notes: "",
    correction: "",
    decisions: {},
    no_error: false,
    missed: [],
    ...c.review,
  });
  const [err, setErr] = useState(""),
    [busy, setBusy] = useState(false);
  const all = [...c.flags, ...c.suggestions];
  function change(p: Partial<Review>) {
    set({ ...v, ...p });
  }
  async function submit() {
    setBusy(true);
    setErr("");
    try {
      await request("/runs/" + run.id + "/rows/" + r.position + "/review", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          model: c.model,
          revision: r.revision,
          blind,
          review: v,
        }),
      });
      save();
    } catch (e) {
      setErr(error(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="editor stack">
      {all.map((f, i) => (
        <div key={i} className="finding">
          <div className="spread">
            <span className={"pill " + f.severity}>{label(f.severity)}</span>
            <strong>{label(f.code)}</strong>
            <small>
              {f.method} · {f.version} · −{f.deduction}
            </small>
          </div>
          <p>{f.explanation}</p>
          <div className="evidence">
            <small>Source evidence</small>
            <div dir="rtl" lang="ar">
              {f.source || "—"}
            </div>
            <small>Translation evidence</small>
            <div>{f.target || "—"}</div>
          </div>
          {f.suggestion && <p>Suggested term · {f.suggestion}</p>}
          <select
            aria-label={"Decision for " + f.code}
            value={v.decisions[i] || ""}
            disabled={v.no_error}
            onChange={(e) => {
              const d = { ...v.decisions };
              if (e.target.value) d[i] = e.target.value;
              else delete d[i];
              change({ decisions: d });
            }}
          >
            <option value="">Unreviewed</option>
            <option value="confirmed">Confirm issue</option>
            <option value="dismissed">Dismiss false alarm</option>
            <option value="unsure">Unsure</option>
          </select>
        </div>
      ))}
      {v.missed.map((item, i) => {
        function edit(p: Partial<typeof item>) {
          change({
            missed: v.missed.map((x, j) => (j === i ? { ...x, ...p } : x)),
          });
        }
        return (
          <div className="finding stack" key={i}>
            <div className="spread">
              <strong>Missed error</strong>
              <button
                aria-label="Remove missed error"
                onClick={() =>
                  change({ missed: v.missed.filter((_, j) => j !== i) })
                }
              >
                <Trash2 />
              </button>
            </div>
            <select
              aria-label="Missed category"
              value={item.category}
              onChange={(e) => edit({ category: e.target.value })}
            >
              {missedTypes.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
            <select
              aria-label="Missed severity"
              value={item.severity}
              onChange={(e) => edit({ severity: e.target.value })}
            >
              {grades.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
            <textarea
              aria-label="Describe missed error"
              placeholder="Describe the missing or changed information"
              maxLength={1000}
              value={item.explanation}
              onChange={(e) => edit({ explanation: e.target.value })}
            />
          </div>
        );
      })}
      <button
        disabled={v.no_error || v.missed.length >= 20}
        onClick={() =>
          change({
            missed: [
              ...v.missed,
              { category: "Omission", severity: "major", explanation: "" },
            ],
          })
        }
      >
        <Plus />
        Add missed error
      </button>
      <label>
        Corrected English
        <textarea
          dir="ltr"
          value={v.correction}
          disabled={v.no_error}
          maxLength={10000}
          onChange={(e) => change({ correction: e.target.value })}
        />
      </label>
      <label>
        Reviewer notes
        <textarea
          dir="auto"
          value={v.notes}
          maxLength={5000}
          onChange={(e) => change({ notes: e.target.value })}
        />
      </label>
      <label className="choice">
        <input
          type="checkbox"
          checked={v.no_error}
          disabled={!!v.correction || !!v.missed.length}
          onChange={(e) =>
            change({
              no_error: e.target.checked,
              decisions: e.target.checked
                ? Object.fromEntries(all.map((_, i) => [i, "dismissed"]))
                : {},
            })
          }
        />
        Reviewed with no error
      </label>
      {err && <p role="alert">{err}</p>}
      <button
        className="primary"
        disabled={busy || v.missed.some((x) => !x.explanation.trim())}
        onClick={submit}
      >
        <Save />
        {busy ? "Saving…" : "Save review"}
      </button>
    </div>
  );
}

export function Queue({
  run,
  filter,
  review,
  blind,
  setBlind,
  saved,
}: {
  run: Run;
  filter: string;
  review: boolean;
  blind: boolean;
  setBlind: (b: boolean) => void;
  saved: () => void;
}) {
  const [data, setData] = useState<Page<Row>>(),
    [err, setErr] = useState(""),
    [offset, setOffset] = useState(0),
    [loading, setLoading] = useState(false);
  const [params, update] = useState({
    q: "",
    model: "",
    severity: filter === "critical" ? filter : "",
    category: filter === "critical" ? "" : filter,
    status: "",
    different: "false",
    sort: "position",
    desc: "false",
  });
  const [revision, setRevision] = useState(0),
    [message, setMessage] = useState("");
  const names = blind ? Object.values(run.aliases).sort() : run.models;
  const categories = Array.from(
    new Set([
      ...Object.values(run.summary).flatMap((x) => Object.keys(x.categories)),
      ...missedTypes,
    ]),
  );
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      setLoading(true);
      setErr("");
      const query = new URLSearchParams({
        ...params,
        blind: String(blind),
        offset: String(offset),
        limit: "5",
      });
      request<Page<Row>>("/runs/" + run.id + "/rows?" + query)
        .then((d) => {
          if (active) setData(d);
        })
        .catch((e) => {
          if (active) setErr(error(e));
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, 160);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [params, offset, blind, revision, run.id]);
  function change(k: keyof typeof params, v: string) {
    setOffset(0);
    update({ ...params, [k]: v });
    setMessage("");
  }
  function select(
    k: "category" | "status" | "severity" | "model",
    title: string,
    options: string[],
  ) {
    return (
      <select
        aria-label={title}
        value={params[k]}
        onChange={(e) => change(k, e.target.value)}
      >
        <option value="">{title}</option>
        {options.map((x) => (
          <option key={x} value={x}>
            {k === "model" ? x : label(x)}
          </option>
        ))}
      </select>
    );
  }
  return (
    <div className="stack">
      <div className="panel pad stack">
        <div className="spread">
          <div>
            <h2>{data ? data.total + " matching rows" : "Searching rows…"}</h2>
            <p>
              {blind
                ? "Stable aliases hide model identities in this view."
                : "All candidates are shown for each matching source."}
            </p>
          </div>
          {review && (
            <button
              onClick={() => {
                setData(undefined);
                setBlind(!blind);
                change("model", "");
              }}
            >
              {blind ? <Eye /> : <EyeOff />}
              {blind ? "Reveal models" : "Blind review"}
            </button>
          )}
        </div>
        <div className="filters">
          <label className="search">
            <Search />
            <input
              placeholder="Search source, translation or ID"
              aria-label="Search rows"
              value={params.q}
              onChange={(e) => change("q", e.target.value)}
            />
          </label>
          {select("model", "All models", names)}
          {select("severity", "All severities", grades)}
          {select("category", "All categories", categories)}
          {select("status", "All statuses", [
            "unreviewed",
            "confirmed",
            "dismissed",
            "unsure",
            "no error",
            "corrected",
          ])}
        </div>
        <div className="spread">
          <label className="choice">
            <input
              type="checkbox"
              checked={params.different === "true"}
              onChange={(e) => change("different", String(e.target.checked))}
            />
            Different outcomes only
          </label>
          <div className="actions">
            <select
              aria-label="Order by"
              value={params.sort}
              onChange={(e) => change("sort", e.target.value)}
            >
              <option value="position">Source order</option>
              <option value="score">Lowest score</option>
              <option value="flags">Flag count</option>
            </select>
            <button
              onClick={() => change("desc", String(params.desc === "false"))}
            >
              {params.desc === "true" ? "Descending" : "Ascending"}
            </button>
          </div>
        </div>
      </div>
      {message && (
        <div className="notice" role="status">
          <Check />
          {message}
        </div>
      )}
      {err && <p role="alert">{err}</p>}
      {loading && <small role="status">Loading translations…</small>}
      {data && !data.total && (
        <p className="panel pad">
          No rows match your filters. Try another category or search.
        </p>
      )}
      {data?.items.map((r) => (
        <article key={r.position} className="panel row">
          <div className="pad">
            <div className="spread">
              <strong>
                Row {r.position} · {r.id}
              </strong>
              <small>Arabic source</small>
            </div>
            <p lang="ar" dir="rtl">
              {r.source}
            </p>
            {r.reference && (
              <div className="reference">
                <small>English reference</small>
                <p dir="ltr">{r.reference}</p>
              </div>
            )}
          </div>
          <div className="candidates">
            {r.candidates.map((c) => (
              <div className="candidate" key={c.model}>
                <div className="spread">
                  <h3>{c.model}</h3>
                  <span title="Heuristic screening score" className="pill">
                    Heuristic {c.score}/100
                  </span>
                </div>
                <p className="translation" dir="ltr">
                  {c.text.trim() ? c.text : <em>Blank translation</em>}
                </p>
                <div className="actions">
                  {!c.flags.length ? (
                    <span className="pill good">No flags detected</span>
                  ) : (
                    c.flags.map((f) => (
                      <span
                        key={f.code}
                        className={"pill " + f.severity}
                        title={f.explanation}
                      >
                        {f.category} · {f.severity}
                      </span>
                    ))
                  )}
                </div>
                <small>
                  Semantic · {c.semantic}
                  {c.suggestions.length
                    ? " · " + c.suggestions.length + " suggestions"
                    : ""}
                  <br />
                  Reference token F1 · {c.reference_overlap ?? "Not run"}
                  <br />
                  Review · {label(c.status)}
                </small>
                <details
                  open={review && r.position === data.items[0]?.position}
                >
                  <summary>
                    {review ? "Review translation" : "Evidence & review"}
                    <ChevronDown />
                  </summary>
                  <Editor
                    key={JSON.stringify(c.review)}
                    {...{ r, c, run, blind }}
                    save={() => {
                      setRevision((x) => x + 1);
                      setMessage("Review saved for " + r.id + " · " + c.model);
                      saved();
                    }}
                  />
                </details>
              </div>
            ))}
          </div>
        </article>
      ))}
      {data && (
        <Pager
          total={data.total}
          size={5}
          offset={offset}
          set={(x) => {
            setOffset(x);
            window.scrollTo(0, 0);
          }}
        />
      )}
    </div>
  );
}
