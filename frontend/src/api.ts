export const API = "/api/v1";
export async function request<T>(
  path: string,
  options?: RequestInit,
): Promise<T> {
  const r = await fetch(API + path, options);
  if (r.status === 401 && path !== "/login" && path !== "/session")
    location.reload();
  if (!r.ok)
    throw Error(
      (await r.json().catch(() => ({}))).detail || "Request failed. Try again.",
    );
  return r.status === 204 ? (undefined as T) : await r.json();
}
export type Summary = {
  rows: number;
  blank: number;
  flagged: number;
  critical: number;
  score: number | null;
  flags: number;
  categories: Record<string, number>;
  unreviewed: number;
  unsure: number;
  confirmed: number;
  confirmed_rows: number;
  reviewed: number;
  references: number;
  bleu: number | null;
  chrf: number | null;
  overlap: number | null;
  judge_completed: number;
  judge_failures: number;
  judge_flags: number;
};
export type Run = {
  domain_label?: string;
  id: string;
  name: string;
  total: number;
  processed: number;
  created: string;
  status: string;
  digest: string;
  models: string[];
  summary: Record<string, Summary>;
  aliases: Record<string, string>;
  config: {
    domain?: { id: string; label: string; focus: string };
    rules: {
      glossary: Glossary;
      weights: Record<string, number>;
      version: string;
      checks: string[];
    };
    judge?: { model: string; processed: number };
  };
};
export type Glossary = Record<string, [string[], string[]]>;
export type Settings = {
  checks: string[];
  weights: Record<string, number>;
  limits: Record<string, number>;
  domains: Record<string, { label: string; focus: string; glossary: Glossary }>;
  glossary_limits: { terms: number; length: number };
  judge: boolean;
  judge_picker: boolean;
};
export type Finding = {
  code: string;
  category: string;
  status: string;
  severity: string;
  source: string | null;
  target: string | null;
  method: string;
  version: string;
  explanation: string;
  suggestion: string | null;
  deduction: number;
};
export type Review = {
  decisions: Record<string, string>;
  notes: string;
  no_error: boolean;
  correction: string;
  missed: { category: string; severity: string; explanation: string }[];
};
export type Candidate = {
  model: string;
  text: string;
  score: number;
  reference_overlap: number | null;
  flags: Finding[];
  suggestions: Finding[];
  status: string;
  review: Partial<Review>;
  semantic: string;
};
export type Row = {
  position: number;
  revision: number;
  id: string;
  source: string;
  reference: string;
  candidates: Candidate[];
};
export type Page<T> = { total: number; items: T[] };
export type Preview = {
  headers: string[];
  rows: string[][];
  count: number;
  suggested: string[];
};
export const date = (value: string) =>
  new Date(value).toLocaleString("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
  });
export const label = (s: string) =>
  s.replaceAll("_", " ").replace(/^./, (x) => x.toUpperCase());
export const error = (e: unknown) =>
  e instanceof Error ? e.message : "Unexpected error";
export const pretty = (n: number) => n.toLocaleString("en-US");
