import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  PanelLeft,
  LayoutGrid,
  Plus,
  SquarePlus,
  Database,
  Columns2,
  ChartNoAxesColumn,
  MessageSquareWarning,
  ListChecks,
  History as HistoryIcon,
  Files,
  Settings2,
  Sun,
  Moon,
  ShieldCheck,
  Languages,
  Menu,
  X,
  ChevronRight,
} from "lucide-react";
import { Run, Page, Settings, request, date, error, label } from "./api";
import { Analytics } from "./analytics";
import { History, NewEvaluation, Preferences, Welcome } from "./setup";
import { Queue } from "./review";
import { Gate, Activity, SignOut } from "./team";
import { Validation, Regressions } from "./validation";
import { ClipboardCheck, GitCompareArrows, ScrollText } from "lucide-react";
import "./style.css";

const pages = [
  "Overview",
  "New evaluation",
  "Datasets",
  "Translation comparison",
  "Error analysis",
  "Model benchmarking",
  "Human review",
  "Evaluation history",
  "Reports",
  "Settings",
  "Validation",
  "Regression tests",
  "Activity log",
];
const icons = [
  LayoutGrid,
  SquarePlus,
  Database,
  Columns2,
  MessageSquareWarning,
  ChartNoAxesColumn,
  ListChecks,
  HistoryIcon,
  Files,
  Settings2,
  ClipboardCheck,
  GitCompareArrows,
  ScrollText,
];
const captions = [
  "Monitor translation quality and review progress.",
  "Map a file and choose your screening methods.",
  "Manage the data stored with each evaluation.",
  "Compare model output against the same Arabic source.",
  "Explore screening flags and inspect their evidence.",
  "Compare counts on the same set of sources.",
  "Validate findings and record independent decisions.",
  "Reopen a saved evaluation or remove it from local storage.",
  "Download a snapshot with rule settings and human decisions.",
  "Manage evaluation defaults and view local configuration.",
  "Measure screening performance against independent decisions.",
  "Compare matched candidates across models or revisions.",
  "Inspect changes and exports in this workspace.",
];
function App({ team, workspace }: { team: boolean; workspace: string }) {
  const [page, setPage] = useState(
    pages.find((_, i) => location.hash === "#" + i) || pages[0],
  );
  const [dark, setDark] = useState(localStorage.theme === "dark"),
    [collapsed, collapse] = useState(false),
    [menu, setMenu] = useState(false);
  const [cfg, setCfg] = useState<Settings>(),
    [run, setRun] = useState<Run>(),
    [ready, setReady] = useState(false),
    [err, setErr] = useState(""),
    [demo, setDemo] = useState(false),
    [filter, setFilter] = useState("");
  const [blind, setBlind] = useState(sessionStorage.blind === "true"),
    [tick, setTick] = useState(0);
  const active = pages.indexOf(page),
    hidden = blind && active === 6;
  function go(next: string, f = "") {
    setPage(next);
    setFilter(f);
    setMenu(false);
    setErr("");
    setDemo(false);
    history.replaceState(null, "", "#" + pages.indexOf(next));
    window.scrollTo(0, 0);
  }
  function open(r: Run) {
    setRun(r);
    localStorage.run = r.id;
    go("Overview");
    setTick((t) => t + 1);
  }
  async function load(id?: string) {
    try {
      let rid = id;
      if (!rid) {
        const runs = await request<Page<Run>>("/runs?limit=1");
        rid = runs.items[0]?.id;
      }
      if (rid) {
        const r = await request<Run>(
          "/runs/" + rid + (hidden ? "?blind=true" : ""),
        );
        setRun(r);
        localStorage.run = r.id;
      } else {
        setRun(undefined);
        delete localStorage.run;
      }
    } catch (e) {
      if (id && error(e).includes("not found")) return load();
      setErr(error(e));
    } finally {
      setReady(true);
    }
  }
  useEffect(() => {
    request<Settings>("/settings")
      .then(setCfg)
      .catch((e) => setErr(error(e)));
  }, []);
  useEffect(() => {
    void load(localStorage.run);
  }, [tick, hidden]);
  useEffect(() => {
    if (run?.status === "running" || run?.status === "judging") {
      const id = setTimeout(() => load(run.id), 700);
      return () => clearTimeout(id);
    }
  }, [run]);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.theme = dark ? "dark" : "light";
  }, [dark]);
  function content() {
    if (!cfg || !ready)
      return err ? null : <p role="status">Opening local workspace…</p>;
    if (active === 1)
      return (
        <NewEvaluation
          cfg={cfg}
          demo={demo}
          done={open}
          workspace={workspace}
        />
      );
    if (active === 12) return <Activity />;
    if (active === 9) return <Preferences cfg={cfg} workspace={workspace} />;
    if (active === 2 || active === 7)
      return (
        <History datasets={active === 2} open={open} refresh={() => load()} />
      );
    if (!run)
      return (
        <Welcome
          start={(d) => {
            go("New evaluation");
            setDemo(d);
          }}
        />
      );
    if (!hidden && run.name === "Blind evaluation" && !run.digest)
      return <p>Revealing model names…</p>;
    if (run.status === "judging")
      return (
        <section className="panel pad stack">
          <h2>Local semantic checks</h2>
          <progress value={run.config.judge?.processed} max={run.total} />
          <p>
            Rules complete. {run.config.judge?.model} processed{" "}
            {run.config.judge?.processed} / {run.total} sources.
          </p>
          <button
            onClick={() =>
              request("/runs/" + run.id + "/cancel", { method: "POST" }).catch(
                (e) => setErr(error(e)),
              )
            }
          >
            Stop judge and keep results
          </button>
        </section>
      );
    if (run.status === "running")
      return (
        <section className="panel pad stack">
          <h2>Evaluating translations</h2>
          <progress value={run.processed} max={run.total} />
          <p>
            {run.processed} / {run.total} rows
          </p>
          <button
            onClick={() =>
              request("/runs/" + run.id + "/cancel", { method: "POST" }).catch(
                (e) => setErr(error(e)),
              )
            }
          >
            Cancel evaluation
          </button>
        </section>
      );
    if (!run.config) return <p>Opening results…</p>;
    if (!Object.keys(run.summary).length || !run.processed)
      return (
        <div role="alert">
          Evaluation {run.status}. Start a new evaluation to retry.
        </div>
      );
    if (active === 10) return <Validation key={run.id} run={run} team={team} />;
    if (active === 11) return <Regressions key={run.id} run={run} />;
    if (active === 3 || active === 6)
      return (
        <Queue
          key={run.id + page + filter}
          run={run}
          review={active === 6}
          filter={filter}
          blind={hidden}
          setBlind={(v) => {
            setBlind(v);
            sessionStorage.blind = String(v);
          }}
          saved={() => load(run.id)}
        />
      );
    return <Analytics run={run} go={go} page={page} />;
  }
  return (
    <div
      className={
        "shell " + (collapsed ? "compact " : "") + (menu ? "menu" : "")
      }
    >
      {menu && (
        <button
          aria-label="Close navigation"
          className="shade"
          onClick={() => setMenu(false)}
        />
      )}
      <aside>
        <div className="brand">
          <div className="logo">
            <Languages />
          </div>
          <strong>
            AI Translation
            <br />
            Quality Auditor
          </strong>
          <button
            className="mobile bare"
            aria-label="Close menu"
            onClick={() => setMenu(false)}
          >
            <X />
          </button>
        </div>
        <nav>
          {pages.map((p, i) => {
            const Icon = icons[i];
            return (
              <div key={p}>
                {[0, 3, 7, 10].includes(i) && (
                  <div className="group">
                    {i === 0
                      ? "Workspace"
                      : i === 3
                        ? "Evaluation"
                        : i === 10
                          ? "Quality assurance"
                          : "Management"}
                  </div>
                )}
                <button
                  title={p}
                  aria-label={p}
                  aria-current={p === page ? "page" : undefined}
                  onClick={() => go(p)}
                >
                  <Icon />
                  <span>{p}</span>
                </button>
              </div>
            );
          })}
        </nav>
        <div className="local">
          <ShieldCheck />
          <div>
            <strong>Local workspace</strong>
            <small>Data stays on this device</small>
          </div>
        </div>
      </aside>
      <div className="body">
        <header>
          <div className="actions">
            <button
              className="desktop bare"
              aria-label="Collapse sidebar"
              onClick={() => collapse(!collapsed)}
            >
              <PanelLeft />
            </button>
            <button
              className="mobile bare"
              aria-label="Open menu"
              onClick={() => setMenu(true)}
            >
              <Menu />
            </button>
            <span className="crumb">
              Workspace <ChevronRight />
            </span>
            <strong>{page}</strong>
          </div>
          <div className="actions">
            <span className="online">
              <i />
              {team ? workspace : "Local"}
            </span>
            {team && <SignOut />}
            <button
              aria-label="Toggle color mode"
              className="bare"
              onClick={() => setDark(!dark)}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
          </div>
        </header>
        <main>
          <div className="spread heading">
            <div>
              <h1>{active === 0 ? "Evaluation overview" : page}</h1>
              <p>{captions[active]}</p>
            </div>
            {active !== 1 && active !== 9 && (
              <button className="primary" onClick={() => go("New evaluation")}>
                <Plus />
                New evaluation
              </button>
            )}
          </div>
          {err && <p role="alert">{err}</p>}
          {run && ![1, 2, 7, 9, 12].includes(active) && (
            <div className="spread context">
              <button className="link" onClick={() => go("Evaluation history")}>
                <Database />
                {hidden ? "Blind evaluation" : run.name}
                <ChevronRight />
              </button>
              <small>
                {date(run.created)} · {label(run.status)} · {run.processed}/
                {run.total} sources
              </small>
            </div>
          )}
          {content()}
        </main>
      </div>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  <Gate>
    {(s) => <App team={s.enabled} workspace={s.member?.workspace || "local"} />}
  </Gate>,
);
