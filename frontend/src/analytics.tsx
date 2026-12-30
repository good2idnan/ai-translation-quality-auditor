import { useState } from "react";
import { GlossaryTable } from "./domain";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  PieChart,
  Pie,
  Cell,
} from "recharts";
import {
  AlertTriangle,
  ArrowRight,
  ArrowUpDown,
  CheckCheck,
  Download,
  Flag,
  Info,
  Languages,
  Printer,
} from "lucide-react";
import { Run, Summary, API, pretty, label, date } from "./api";
export type Navigate = (page: string, filter?: string) => void;
type Props = { run: Run; go: Navigate };
const colors = [
  "#5458df",
  "#10a891",
  "#e9a444",
  "#e26577",
  "#5d9adb",
  "#a577d5",
  "#8191a8",
];
const tooltip = {
  background: "var(--panel)",
  border: "1px solid var(--line)",
  borderRadius: 9,
  color: "var(--ink)",
  fontSize: 12,
};
const hint =
  "Mean heuristic screening score across all rows including blanks. Higher means fewer rule penalties. This is not translation accuracy.";
function Benchmark({ run, full = false }: { run: Run; full?: boolean }) {
  const [sort, setSort] = useState<keyof Summary>("flagged"),
    [asc, setAsc] = useState(true);
  const fields: [keyof Summary, string][] = [
    ["rows", "Rows"],
    ["flagged", "Flagged"],
    ["critical", "Critical"],
    ["blank", "Blank"],
    ["unreviewed", "Open flags"],
    ["confirmed_rows", "Confirmed rows"],
    ["score", "Heuristic / 100"],
  ];
  if (full)
    fields.push(
      ["flags", "Rule flags"],
      ["confirmed", "Confirmed errors"],
      ["reviewed", "Reviewed"],
      ["references", "Reference pairs"],
      ["overlap", "Token F1"],
      ["bleu", "Corpus BLEU"],
      ["chrf", "chrF2"],
      ["judge_completed", "Judged"],
      ["judge_flags", "Suggestions"],
      ["judge_failures", "Judge failures"],
      ["unsure", "Unsure"],
    );
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Model</th>
            {fields.map(([k, title]) => (
              <th key={k} title={k === "score" ? hint : title}>
                <button
                  className="bare"
                  onClick={() => {
                    setSort(k);
                    setAsc(k === sort ? !asc : true);
                  }}
                >
                  {title}
                  <ArrowUpDown />
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Object.entries(run.summary)
            .sort(
              (a, b) =>
                (Number(a[1][sort]) - Number(b[1][sort])) * (asc ? 1 : -1),
            )
            .map(([m, s]) => (
              <tr key={m}>
                <td>
                  <strong>{m}</strong>
                </td>
                {fields.map(([k]) => (
                  <td
                    key={k}
                    className={k === "critical" && s.critical ? "danger" : ""}
                  >
                    {s[k] == null ? "—" : String(s[k])}
                    {k === "unreviewed"
                      ? " / " + (s.flags + s.judge_flags)
                      : ""}
                  </td>
                ))}
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  );
}
export function Analytics({ run, go, page }: { page: string } & Props) {
  const list = Object.entries(run.summary).map(([name, s]) => ({
    name,
    ...s,
    other: s.flagged - s.critical,
    clean: s.rows - s.flagged,
  }));
  const sum = (key: keyof Summary) =>
    list.reduce((n, s) => n + Number(s[key]), 0);
  const categories: Record<string, number> = {};
  list.forEach((s) =>
    Object.entries(s.categories).forEach(
      ([k, v]) => (categories[k] = (categories[k] || 0) + v),
    ),
  );
  const allSlices = Object.entries(categories)
    .map(([name, value]) => ({ name, value }))
    .sort((a, b) => b.value - a.value);
  const slices =
    allSlices.length > 7
      ? [
          ...allSlices.slice(0, 6),
          {
            name: "Other categories",
            value: allSlices.slice(6).reduce((n, s) => n + s.value, 0),
          },
        ]
      : allSlices;
  const report = page === "Reports",
    analysis = page === "Error analysis",
    benchmark = page === "Model benchmarking";
  const stats = [
    {
      name: "Translations",
      n: sum("rows"),
      Icon: Languages,
      sub: run.processed + " rows × " + list.length + " models",
      to: "Translation comparison",
    },
    {
      name: "Flagged translations",
      n: sum("flagged"),
      Icon: Flag,
      sub: sum("flags") + " rule findings",
      to: "Error analysis",
    },
    {
      name: "Critical translations",
      n: sum("critical"),
      Icon: AlertTriangle,
      sub: "At least one critical flag",
      to: "Human review",
    },
    {
      name: "Human reviewed",
      n: sum("reviewed"),
      Icon: CheckCheck,
      sub: sum("confirmed_rows") + " with confirmed errors",
      to: "Human review",
    },
  ];
  return (
    <div className="stack">
      {report && (
        <section className="panel pad stack">
          <h2>AI Translation Quality Auditor</h2>
          <p>
            {run.name} · {date(run.created)} · Run {run.id}
          </p>
          <p>SHA-256 · {run.digest}</p>
          <div className="actions no-print">
            {["xlsx", "csv", "json"].map((k) => (
              <a
                href={API + "/runs/" + run.id + "/export/" + k}
                key={k}
                download
              >
                <Download />
                {k.toUpperCase()}
              </a>
            ))}
            <button onClick={() => window.print()}>
              <Printer />
              Print / Save PDF
            </button>
          </div>
        </section>
      )}
      {!analysis && !benchmark && (
        <div className="stats">
          {stats.map(({ Icon, name, n, sub, to }, i) => (
            <button
              className="panel stat"
              key={name}
              onClick={() => go(to, i === 2 ? "critical" : "")}
            >
              <span>
                <span className={"badge b" + i}>
                  <Icon />
                </span>
                {name}
              </span>
              <b>{pretty(n)}</b>
              <small>{sub}</small>
            </button>
          ))}
        </div>
      )}
      {!benchmark && (
        <div className="charts">
          <section className="panel pad">
            <h2>Screening by model</h2>
            <p>Unique translations by highest rule severity</p>
            <div className="plot">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={list}
                  margin={{ top: 20, left: -20, right: 10, bottom: 0 }}
                  barCategoryGap="28%"
                >
                  <CartesianGrid
                    vertical={false}
                    stroke="var(--line)"
                    strokeDasharray="4 4"
                  />
                  <XAxis
                    dataKey="name"
                    tickFormatter={(s) =>
                      s.length > 15 ? s.slice(0, 12) + "…" : s
                    }
                    axisLine={false}
                    tickLine={false}
                    tickMargin={10}
                  />
                  <YAxis
                    allowDecimals={false}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    contentStyle={tooltip}
                    cursor={{ fill: "var(--soft)" }}
                  />
                  <Bar
                    name="No flags"
                    dataKey="clean"
                    stackId="a"
                    maxBarSize={58}
                    fill="#17aa99"
                    isAnimationActive={false}
                  />
                  <Bar
                    name="Other flags"
                    dataKey="other"
                    stackId="a"
                    maxBarSize={58}
                    fill="#e9a444"
                    isAnimationActive={false}
                  />
                  <Bar
                    name="Critical"
                    dataKey="critical"
                    stackId="a"
                    maxBarSize={58}
                    fill="#e26577"
                    radius={[5, 5, 0, 0]}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="legend">
              {["No flags", "Other flags", "Critical"].map((k, i) => (
                <small key={k}>
                  <i
                    style={{ background: ["#17aa99", "#e9a444", "#e26577"][i] }}
                  />
                  {k}
                </small>
              ))}
            </div>
          </section>
          <section className="panel pad">
            <h2>Flag distribution</h2>
            <p>Rule findings across models</p>
            {slices.length ? (
              <div className="ringbox">
                <div className="donut">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        isAnimationActive={false}
                        data={slices}
                        dataKey="value"
                        innerRadius="70%"
                        outerRadius="98%"
                        stroke="var(--panel)"
                        paddingAngle={1}
                      >
                        {slices.map((s, i) => (
                          <Cell key={s.name} fill={colors[i % colors.length]} />
                        ))}
                      </Pie>
                      <Tooltip contentStyle={tooltip} />
                    </PieChart>
                  </ResponsiveContainer>
                  <strong>
                    {sum("flags")}
                    <small>Flags</small>
                  </strong>
                </div>
                <div className="key">
                  {slices.map((s, i) => (
                    <button
                      key={s.name}
                      title="Inspect matching rows"
                      onClick={() =>
                        s.name === "Other categories"
                          ? go("Error analysis")
                          : go("Human review", s.name)
                      }
                    >
                      <i style={{ background: colors[i % colors.length] }} />
                      {s.name}
                      <strong>{s.value}</strong>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <p className="pad">No flags detected</p>
            )}
          </section>
        </div>
      )}
      {analysis && (
        <section className="panel">
          <h2 className="pad">Findings by category</h2>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Category</th>
                  {list.map((s) => (
                    <th key={s.name}>{s.name}</th>
                  ))}
                  <th>All flags</th>
                </tr>
              </thead>
              <tbody>
                {allSlices.map((s) => (
                  <tr key={s.name}>
                    <td>
                      <button
                        className="link"
                        onClick={() => go("Human review", s.name)}
                      >
                        {s.name}
                      </button>
                    </td>
                    {list.map((m) => (
                      <td key={m.name}>{m.categories[s.name] || 0}</td>
                    ))}
                    <td>{s.value}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {!analysis && (
        <section className="panel">
          <div className="spread pad">
            <h2>Model comparison</h2>
            <button
              className="link no-print"
              onClick={() =>
                go(benchmark ? "Translation comparison" : "Model benchmarking")
              }
            >
              {benchmark ? "Inspect rows" : "All metrics"}
              <ArrowRight />
            </button>
          </div>
          <Benchmark run={run} full={benchmark || report} />
          <div className="note">
            <Info />
            {hint}
          </div>
        </section>
      )}
      {(benchmark || report) && (
        <section className="panel pad stack">
          <h2>Methods and coverage</h2>
          <strong>Domain · {run.config.domain?.label ?? "Healthcare"}</strong>
          {run.config.judge && run.config.domain && (
            <p>Judge focus · {run.config.domain.focus}</p>
          )}
          {run.config.rules.checks.includes("terminology") && (
            <GlossaryTable glossary={run.config.rules.glossary} />
          )}
          <p>
            {run.config.rules.version} ·{" "}
            {run.config.rules.checks.map(label).join(", ")}
          </p>
          <p>
            Start at 100, subtract{" "}
            {Object.entries(run.config.rules.weights)
              .map(([k, v]) => v + " per " + k)
              .join(", ")}
            . Minimum 0. Blank translations receive 0. Reviews and judge
            suggestions do not change this value.
          </p>
          <p>
            BLEU and chrF2 measure corpus overlap on a 0–100 scale using the
            same reference-covered rows, including blanks. Token F1 measures
            word overlap only on evaluated reference pairs. A paraphrase can
            have low overlap. Open flags include unreviewed rules and judge
            suggestions. Confirmed errors include reviewer additions.
          </p>
          <p>
            Semantic checks ·{" "}
            {run.config.judge ? run.config.judge.model : "Not run"} ·{" "}
            {sum("judge_completed")} / {sum("rows")} completed ·{" "}
            {sum("judge_failures")} failures
          </p>
        </section>
      )}
    </div>
  );
}
