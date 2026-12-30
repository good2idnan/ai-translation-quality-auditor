import { useEffect, useState } from "react";
import { Cpu, RefreshCw } from "lucide-react";
import { error, request } from "./api";

type Inventory = {
  models: { name: string; size: number | null }[];
  default: string | null;
};

export function useJudgeChoice(workspace: string, preferences = false) {
  const key = "transaudit.judge." + workspace;
  const [active, enable] = useState(false);
  const [wanted, choose] = useState(() => localStorage.getItem(key) ?? "");
  const [inventory, setInventory] = useState<Inventory>();
  const [message, setMessage] = useState("");
  const [revision, reload] = useState(0);
  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    request<Inventory>("/judge/models", { signal: controller.signal })
      .then((data) => {
        if (!controller.signal.aborted) setInventory(data);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setMessage(error(e));
      });
    return () => controller.abort();
  }, [active, revision]);

  function refresh(on = true) {
    setInventory(undefined);
    setMessage("");
    enable(on);
    reload((n) => n + 1);
  }
  const target = wanted || (!preferences && inventory?.default) || "";
  const selected = inventory?.models.some((m) => m.name === target)
    ? target
    : "";
  return {
    active,
    refresh,
    inventory,
    message,
    wanted,
    choose,
    selected,
    loading: active && !inventory && !message,
    save() {
      if (wanted) localStorage.setItem(key, wanted);
      else localStorage.removeItem(key);
    },
  };
}

export function JudgePicker({
  choice,
  available,
  disabled = false,
  preferences = false,
  changed,
}: {
  choice: ReturnType<typeof useJudgeChoice>;
  available: boolean;
  disabled?: boolean;
  preferences?: boolean;
  changed?: () => void;
}) {
  const {
    active,
    refresh,
    inventory,
    message,
    wanted,
    choose,
    selected,
    loading,
  } = choice;
  const models = inventory?.models ?? [];
  const modelLabel = preferences ? "Preferred audit model" : "Audit model";
  const missing = !!inventory && !!wanted && !selected;
  const update = (value: string) => {
    choose(value);
    changed?.();
  };
  return (
    <section
      className={"judge-picker" + (active ? " active" : "")}
      aria-label="Local AI judge"
    >
      <div className="spread">
        <div className="actions">
          <Cpu aria-hidden="true" />
          <h3>Local AI judge</h3>
          <small>Ollama</small>
        </div>
        {available && !preferences && (
          <label className="choice">
            <input
              type="checkbox"
              checked={active}
              disabled={disabled}
              onChange={(e) => refresh(e.target.checked)}
            />
            Include local Ollama judge
          </label>
        )}
        {available && preferences && !active && (
          <button onClick={() => refresh()}>Find models</button>
        )}
      </div>
      {!available ? (
        <p>
          Model selection is disabled on this server. Check the Ollama settings
          in the server environment.
        </p>
      ) : (
        <>
          <p>
            {preferences
              ? "Save a preferred audit model for this browser. Each evaluation still starts with AI off."
              : "Check for omissions, added claims and changes in meaning. Suggestions stay separate from the rules score."}
          </p>
          {preferences && !active && wanted && (
            <strong>Preferred model · {wanted}</strong>
          )}
          {active && (
            <>
              <div className="judge-controls">
                <label>
                  {modelLabel}
                  <select
                    aria-label={modelLabel}
                    value={selected}
                    disabled={disabled || loading || !models.length}
                    onChange={(e) => update(e.target.value)}
                  >
                    <option value="" disabled={!preferences}>
                      {loading
                        ? "Looking for installed models…"
                        : preferences
                          ? "No browser preference"
                          : "Choose an installed model"}
                    </option>
                    {models.map(({ name, size }) => (
                      <option key={name} value={name}>
                        {name}
                        {size ? " · " + (size / 1e9).toFixed(1) + " GB" : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  disabled={disabled || loading}
                  onClick={() => refresh()}
                >
                  <RefreshCw
                    aria-hidden="true"
                    className={loading ? "animate-spin" : ""}
                  />
                  Refresh models
                </button>
              </div>
              <div aria-live="polite" className="judge-hint">
                {message ? (
                  <span className="danger">{message}</span>
                ) : loading ? (
                  "Checking the local Ollama service…"
                ) : !models.length ? (
                  "No local text models found. Check ollama list and refresh after installing a model."
                ) : missing ? (
                  <span className="danger">
                    {wanted} is no longer available. Choose another model.
                  </span>
                ) : (
                  <>
                    Connected · {models.length} local{" "}
                    {models.length === 1 ? "model" : "models"} · Sizes show disk
                    usage.
                  </>
                )}
                {preferences && wanted && (
                  <button className="link" onClick={() => update("")}>
                    Clear preference
                  </button>
                )}
              </div>
            </>
          )}
        </>
      )}
    </section>
  );
}
