import { useState, useEffect, ReactNode } from "react";
import {
  CheckCheck,
  Languages,
  RefreshCw,
  LogOut,
  ShieldCheck,
} from "lucide-react";
import { date, error, label, request } from "./api";
export type Member = {
  workspace: string;
  name: string;
  role: "manager" | "reviewer" | "adjudicator";
};
type Session = { enabled: boolean; member: Member | null };
type Rating = Record<string, string>;
type Task = { id: string; created: string; total: number };
type Card = {
  remaining: number;
  position: number;
  source: string;
  reference: string;
  alias: string;
  text: string;
  categories: string[];
  opinions?: { rating: Rating; comment: string }[];
};
type Event = {
  id: number;
  created: string;
  actor: string;
  action: string;
  run_id: string;
  details: Record<string, string | number>;
};
export function SignOut() {
  return (
    <button
      title="Sign out"
      aria-label="Sign out"
      onClick={async () => {
        await request("/logout", { method: "POST" });
        delete localStorage.run;
        delete sessionStorage.blind;
        location.replace(location.pathname);
      }}
    >
      <LogOut />
    </button>
  );
}
export function Gate({ children }: { children: (s: Session) => ReactNode }) {
  const [session, set] = useState<Session>(),
    [message, setErr] = useState(""),
    [busy, pending] = useState(false);
  useEffect(() => {
    request<Session>("/session")
      .then(set)
      .catch((e) => setErr(error(e)));
  }, []);
  if (!session) return <p className="pad">{message || "Opening workspace…"}</p>;
  if (!session.member)
    return (
      <main className="gate">
        <form
          className="panel pad stack"
          onSubmit={async (e) => {
            e.preventDefault();
            pending(true);
            setErr("");
            const key = new FormData(e.currentTarget).get("key");
            try {
              const member = await request<Member>("/login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ key }),
              });
              delete localStorage.run;
              delete sessionStorage.blind;
              set({ ...session, member });
            } catch (e) {
              setErr(error(e));
            } finally {
              pending(false);
            }
          }}
        >
          <div className="logo">
            <Languages />
          </div>
          <h1>AI Translation Quality Auditor</h1>
          <p>Enter your private access key to open your assigned workspace.</p>
          <label>
            Access key
            <input
              type="password"
              required
              autoComplete="current-password"
              name="key"
              maxLength={128}
            />
          </label>
          {message && <p role="alert">{message}</p>}
          <button className="primary" disabled={busy}>
            Sign in
          </button>
        </form>
      </main>
    );
  if (session.member.role !== "manager")
    return <Tasks member={session.member} />;
  return children(session);
}
function Tasks({ member }: { member: Member }) {
  const [tasks, setTasks] = useState<Task[]>([]),
    [rid, choose] = useState(""),
    [item, setItem] = useState<Card>(),
    [err, setErr] = useState(""),
    [busy, setBusy] = useState(false);
  const [comment, notes] = useState(""),
    [rating, setRating] = useState<Rating>({}),
    [clean, mark] = useState(false),
    [saved, setSaved] = useState(false);
  async function refresh(id: string) {
    setBusy(true);
    setErr("");
    setItem(undefined);
    notes("");
    setRating({});
    mark(false);
    try {
      const list = await request<Task[]>("/team/tasks");
      setTasks(list);
      const key = list.some((x) => x.id === id) ? id : list[0]?.id || "";
      choose(key);
      if (key) setItem(await request<Card>("/team/tasks/" + key));
    } catch (e) {
      setErr(error(e));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void refresh("");
  }, []);
  async function submit() {
    if (!item) return;
    setBusy(true);
    try {
      await request("/team/tasks/" + rid, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          position: item.position,
          alias: item.alias,
          rating,
          comment,
        }),
      });
      setSaved(true);
      await refresh(rid);
    } catch (e) {
      setErr(error(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <header>
        <strong>AI Translation Quality Auditor</strong>
        <div className="actions">
          <small>
            {member.workspace} · {member.name}
          </small>
          <SignOut />
        </div>
      </header>
      <main className="stack team-work">
        <div className="spread">
          <h1>
            {member.role === "reviewer" ? "Independent review" : "Adjudication"}
          </h1>
          <button disabled={busy} onClick={() => refresh(rid)}>
            <RefreshCw />
            Refresh
          </button>
        </div>
        {tasks.length > 0 && (
          <label>
            Assigned evaluation
            <select
              value={rid}
              disabled={busy}
              onChange={(e) => {
                setSaved(false);
                void refresh(e.target.value);
              }}
            >
              {tasks.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.id.slice(0, 8)} · {date(t.created)} · {t.total} candidates
                </option>
              ))}
            </select>
          </label>
        )}
        {err && <p role="alert">{err}</p>}
        {saved && (
          <div role="status" className="notice">
            <CheckCheck />
            Decision submitted
          </div>
        )}
        {busy ? (
          <p>Loading assignments…</p>
        ) : !item?.remaining ? (
          <section className="panel pad">
            <h2>
              {tasks.length ? "No pending decisions" : "No assignments yet"}
            </h2>
            <p>Refresh to check for new work.</p>
          </section>
        ) : (
          <section className="panel pad stack">
            <div className="spread">
              <h2>
                Row {item.position} · {item.alias}
              </h2>
              <small>{item.remaining} pending</small>
            </div>
            <div>
              <small>Arabic source</small>
              <p dir="rtl" lang="ar">
                {item.source}
              </p>
            </div>
            {item.reference && (
              <div className="reference">
                <small>English reference</small>
                <p>{item.reference}</p>
              </div>
            )}
            <div>
              <small>English translation</small>
              <p>{item.text || "Blank translation"}</p>
            </div>
            {item.opinions?.map((o, i) => (
              <div className="reference" key={i}>
                <strong>Reviewer {i + 1}</strong>
                <p>
                  {Object.entries(o.rating)
                    .map(([k, v]) => k + " · " + v)
                    .join(", ") || "No error"}
                </p>
                <p>{o.comment}</p>
              </div>
            ))}
            <label className="choice">
              <input
                type="checkbox"
                checked={clean}
                disabled={!!Object.keys(rating).length}
                onChange={(e) => mark(e.target.checked)}
              />
              No translation error
            </label>
            {!clean && (
              <div className="grid sm:grid-cols-3 gap-3">
                {item.categories.map((k) => (
                  <label key={k}>
                    {k}
                    <select
                      value={rating[k] || ""}
                      onChange={(e) => {
                        const v = { ...rating };
                        if (e.target.value) v[k] = e.target.value;
                        else delete v[k];
                        setRating(v);
                      }}
                    >
                      <option value="">None</option>
                      {["minor", "major", "critical"].map((v) => (
                        <option key={v} value={v}>
                          {label(v)}
                        </option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
            )}
            <label>
              Decision notes
              <textarea
                value={comment}
                maxLength={1000}
                onChange={(e) => notes(e.target.value)}
              />
            </label>
            <div className="spread">
              <small>Submitted decisions are final.</small>
              <button
                className="primary"
                disabled={busy || (!clean && !Object.keys(rating).length)}
                onClick={submit}
              >
                <ShieldCheck />
                Submit decision
              </button>
            </div>
          </section>
        )}
      </main>
    </>
  );
}
export function Activity() {
  const [items, set] = useState<Event[]>([]),
    [offset, page] = useState(0),
    [err, setErr] = useState(""),
    [tick, refresh] = useState(0);
  useEffect(() => {
    request<Event[]>("/activity?limit=26&offset=" + offset)
      .then(set)
      .catch((e) => setErr(error(e)));
  }, [offset, tick]);
  return (
    <section className="panel">
      <div className="spread pad">
        <h2>Workspace activity</h2>
        <button onClick={() => refresh((t) => t + 1)}>
          <RefreshCw />
          Refresh
        </button>
      </div>
      {err && <p role="alert">{err}</p>}
      {!items.length ? (
        <p className="pad">No activity recorded yet.</p>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Member</th>
                <th>Action</th>
                <th>Run</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {items.slice(0, 25).map((item) => (
                <tr key={item.id}>
                  <td>{date(item.created)}</td>
                  <td>{item.actor}</td>
                  <td>{label(item.action.replace(".", " "))}</td>
                  <td>{item.run_id.slice(0, 8)}</td>
                  <td className="break-all">
                    {Object.entries(item.details)
                      .map(([k, v]) => label(k) + " " + String(v).slice(0, 32))
                      .join(" · ") || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="actions pad">
        <button disabled={!offset} onClick={() => page(offset - 25)}>
          Previous
        </button>
        <button disabled={items.length <= 25} onClick={() => page(offset + 25)}>
          Next
        </button>
      </div>
    </section>
  );
}
