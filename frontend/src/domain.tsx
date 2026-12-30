import { ChevronDown, Plus, Trash2 } from "lucide-react";
import { Glossary, Settings, label } from "./api";

export type Term = { ar: string; en: string };
export function termError(terms: Term[]) {
  const seen = new Set<string>();
  for (const [i, term] of terms.entries()) {
    const ar = term.ar.trim();
    if (
      !/[ء-ي]/.test(ar) ||
      !term.en.split("|").every((s) => /[a-zA-Z]/.test(s))
    )
      return `Enter Arabic and English wording for term ${i + 1}.`;
    if (seen.has(ar))
      return "Combine repeated Arabic terms using | between English alternatives.";
    seen.add(ar);
  }
  return "";
}

export function GlossaryTable({ glossary }: { glossary: Glossary }) {
  return (
    <details>
      <summary>
        View glossary · {Object.keys(glossary).length} terms <ChevronDown />
      </summary>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Concept</th>
              <th>Arabic</th>
              <th>English alternatives</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(glossary).map(([k, [ar, en]]) => (
              <tr key={k}>
                <td>{label(k)}</td>
                <td dir="rtl">{ar.join("، ")}</td>
                <td>{en.join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export function DomainPicker({
  cfg,
  domain,
  change,
  editor,
  terminology,
  disabled,
}: {
  cfg: Settings;
  domain: string;
  change: (domain: string) => void;
  editor?: { terms: Term[]; update: (terms: Term[]) => void };
  terminology: boolean;
  disabled?: boolean;
}) {
  const profile = cfg.domains[domain];
  const limits = cfg.glossary_limits;
  return (
    <fieldset disabled={disabled} className="stack">
      <div className="grid gap-4 sm:grid-cols-3 items-center">
        <label>
          {editor ? "Evaluation domain" : "Default domain"}
          <select value={domain} onChange={(e) => change(e.target.value)}>
            {Object.entries(cfg.domains)
              .filter(([key]) => editor || key !== "custom")
              .map(([key, item]) => (
                <option key={key} value={key}>
                  {item.label}
                </option>
              ))}
          </select>
        </label>
        <div className="sm:col-span-2">
          <strong>Optional judge focus</strong>
          <p>{profile.focus}</p>
        </div>
      </div>
      {!terminology && (
        <p>
          Enable Terminology in Evaluation methods to apply glossary checks.
        </p>
      )}
      {editor && domain === "custom" ? (
        <>
          <p>
            Enter one Arabic term per row. Separate accepted English
            alternatives with |. Terms are saved with this evaluation and
            included in its reports.
          </p>
          {editor.terms.map((term, i) => (
            <div
              className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] items-end"
              key={i}
            >
              {(["ar", "en"] as const).map((field) => (
                <label key={field}>
                  {field === "ar" ? "Arabic term" : "English alternatives"}{" "}
                  {i + 1}
                  <input
                    dir={field === "ar" ? "rtl" : "ltr"}
                    value={term[field]}
                    placeholder={
                      field === "ar" ? "شحنة" : "shipment | consignment"
                    }
                    maxLength={limits.length}
                    onChange={(e) =>
                      editor.update(
                        editor.terms.map((t, j) =>
                          i === j ? { ...t, [field]: e.target.value } : t,
                        ),
                      )
                    }
                  />
                </label>
              ))}
              <button
                aria-label={`Remove term ${i + 1}`}
                disabled={editor.terms.length === 1}
                onClick={() =>
                  editor.update(editor.terms.filter((_, j) => i !== j))
                }
              >
                <Trash2 />
              </button>
            </div>
          ))}
          <div className="actions">
            <button
              disabled={editor.terms.length >= limits.terms}
              onClick={() =>
                editor.update([...editor.terms, { ar: "", en: "" }])
              }
            >
              <Plus />
              Add term
            </button>
            <small>
              {editor.terms.length} / {limits.terms} terms · {limits.length}{" "}
              characters per field
            </small>
          </div>
          {termError(editor.terms) && (
            <p role="status">{termError(editor.terms)}</p>
          )}
        </>
      ) : (
        <GlossaryTable glossary={profile.glossary} />
      )}
    </fieldset>
  );
}

export function savedDomain(cfg: Settings, workspace: string) {
  const preferred = localStorage.getItem("transaudit.domain." + workspace);
  return preferred &&
    preferred !== "custom" &&
    Object.hasOwn(cfg.domains, preferred)
    ? preferred
    : "general";
}
