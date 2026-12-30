# Validation and benchmarking

## Reproduce the demonstration

Run the following in an activated environment. Choose fresh destinations on each run.

```bash
transaudit compare --dataset examples/sample.csv --models model_a model_b model_c --out results
transaudit labels --report results/report.json --per-stratum 5 --out labels.json
transaudit validate --report results/report.json --labels examples/synthetic-labels.json --out validation.json
transaudit regress --baseline results/report.json --left model_a --report results/report.json --right model_b --out changes.json
```

In the browser, load the demo, choose all three model columns and run the evaluation. In **Validation**, download **synthetic labels**, select the downloaded file under **Completed labels**, and select **Validate labels**. Use **Validation JSON** to keep results. **Regression tests** can compare columns within this run or against an earlier run with matching inputs.

The bundled labels cover 36 invented candidates from 12 sources and include three scripted disputes. They exercise the software only. No results in this fixture came from independent human participants. The engine never reads these labels during scoring.

## Collect independent ratings

1. Freeze a cohort with stable IDs and a versioned sampling plan. Use invented or specifically authorized nonsensitive data. Include Saudi dialect, Modern Standard Arabic, mixed language, long and short statements and paraphrases. Keep all candidates for a source together. Group near-duplicate original statements before inspecting results.
2. In team mode use two bilingual reviewers and a third adjudicator. See [team setup](team.md). In single-user mode, a coordinator can download a JSON template and join its ID/model pairs to a full report locally. Give reviewers only masked translation text, the source, optional reference and opaque IDs. Merge the two decisions into the template after both reviewers finish. Keep label files separate from inputs and from the reviewers whose performance is being measured.
3. Omit `--per-stratum` for all candidates. With a limit, the template chooses up to that many in each nonempty combination of flagged/unflagged, reference present/absent and blank/nonblank target, ordered by a reproducible hash of ID and model. Inspect sample composition before review. Stratification changes prevalence. The reported statistics are unweighted within this sample.
4. Keep `protocol`, `cohort`, `id`, `model` and `candidate_sha256` unchanged. The default `group` is based on the normalized original source, including across IDs. Give related paraphrases the same group manually in external labels. If panel data needs regrouping, export **Panel labels**, edit groups and validate the revised file. The server checks for conflicting group assignments to an identical normalized source. It cannot identify every paraphrase.
5. A rating maps the relevant categories to their highest severity. `{}` means explicitly clean and `null` means unanswered. Disagreements require an adjudicated `final`. Pending cases are excluded from performance. Imported decisions rely on the coordinator for independence and provenance.

```json
{
  "first": {"Polarity": "critical", "Terminology": "minor"},
  "second": {"Polarity": "critical"},
  "final": {"Polarity": "critical"}
}
```

| Category | Use |
| --- | --- |
| Completeness | Blank translation |
| Numbers, Currency, Date, Duration, Percentage, Time, Unit | Use the most specific description of a changed quantity |
| Polarity | Reversed affirmation or negation |
| Terminology | Domain concept or term translated incorrectly |
| Untranslated, Repetition, Length | Residual source, repeated span or extreme length issue |
| Omission, Unsupported addition, Mistranslation | Missing fact, new assertion or distorted meaning. Verify against the original |
| Other | A material error outside the taxonomy |

Use **critical** for a high-consequence meaning change, **major** for a substantive loss of meaning and **minor** for limited impact. Agree on written examples before review. An unusual length or different English wording alone is insufficient evidence for a semantic error.

## Interpreting the report

- Group assignment uses a stable hash of protocol and group, reserving one of five buckets for held-out evaluation. Small samples can be uneven or have an empty split. A fixed threshold is chosen on development examples only when both classes are present. The candidate score at or below the cutoff implies a review request. The objective is highest any-error F1, breaking ties toward the lower cutoff. No server setting changes.
- Precision divides true positives by predictions, recall divides them by actual positives and F1 is the harmonic mean. The unit is one candidate and category, regardless of issue multiplicity. Any-error results are binary. A critical miss includes downgrading a critical category. Undefined values are null. The UI shows a dash.
- The report includes approximate 95% Wilson intervals for precision and recall. These ignore within-source correlation and sampling weights. Cohen's kappa compares binary error presence before adjudication. Exact agreement also considers category and severity. Review full counts and uncertainty before interpreting a high percentage.
- Judge coverage includes successfully completed calls only. Compare `judge` with `rules_on_judged` and `combined_on_judged`. Compare `reviewed` with `rules_on_reviewed` and `combined_on_reviewed` for decided cases. The combined method takes the highest severity per category across available rules and suggestions. Partial reviews, correction-only records and unsure decisions do not count as finalized error labels.
- Keep validation JSON and the original label file. Their fingerprints let you verify the cohort, annotation and candidate versions. Validation uploads are transient. The activity log records the label digest and resolved count. Team votes persist separately.

## Reference overlap and regression

Metric signature `transaudit/1` uses single references, NFC and case-sensitive comparison. Corpus BLEU uses Unicode word and punctuation tokens with clipped 1–4 gram matches per sentence, corpus brevity penalty, effective order and no smoothing. chrF2 uses character orders 1–6 excluding whitespace and averages precision and recall over orders with both denominators before applying F-beta with beta 2. Both use a 0–100 scale. These conventions are local to this package. Do not compare scores across different tokenizers or implementations without a parity study.

Every model uses the same reference-covered rows including blank translations. Missing references are excluded and zero coverage yields null scores. Token F1 remains separate. Corpus scores appear in the model table, JSON and Excel. Older stored evaluations retain their original summaries. Re-evaluate both revisions under this version for comparable metrics.

`regress` checks completed status, rules, glossary, weights, metric settings and the hash of sorted ID and original source/reference pairs. It tolerates reordering with stable explicit IDs. Deltas are current minus baseline. The mean is over paired heuristic scores. The approximate 95% interval uses a normal approximation with standard errors clustered by normalized source, and is absent for one group. New critical counts refer to rows entering the critical state. The changes list tracks score or rule-code changes. Equal scores can conceal altered meaning.

Optional `--max-new-critical` and `--max-mean-drop` accept nonnegative limits. Exceeding either writes the regression JSON and exits with code 3. With neither option the command reports differences only. Set limits only after independent calibration. No model receives an automatic release recommendation.

### Paired bootstrap intervals

In **Regression tests**, select **Estimate 95% intervals for reference metrics** and choose **Compare revisions**. The same option is available on the API with `bootstrap=true` and from the CLI.

```bash
transaudit regress --baseline results/report.json --left model_a --report results/report.json --right model_b --bootstrap --out changes-intervals.json
```

The optional `bootstrap` object includes the method, seed, number of source groups, resample count and `ci95` bounds for `bleu`, `chrf` and `overlap`. BLEU and chrF2 changes use points on a 0–100 scale. Token F1 uses a 0–1 scale. A positive change indicates more reference overlap in the current model. An interval spanning zero is compatible with changes in either direction. Reference overlap alone does not establish a change in translation quality.

The calculation uses the same reference-covered rows as the summary, including blank translations. It groups identical sources after NFKC normalization, case folding and whitespace normalization. It sorts group keys for reproducibility and uses seed 42 to draw 1,000 samples. Each sample draws as many groups as observed with replacement, keeping all rows in each selected group and using the same draws for both models. Each draw recomputes corpus scores from pooled counts and averages the paired token F1 differences over sampled rows. The reported endpoints are the interpolated 2.5th and 97.5th percentiles.

Fewer than two scored source groups produce `ci95: null` with zero resamples. Small or unrepresentative samples, correlated paraphrases across groups and biased references can make the intervals misleading. Older reports without the current metric signatures require re-evaluation for this option. Resampling does not change heuristic scores or gate decisions.

## Optional offline checkpoints

The `score-local` command requires a separate environment with the project and a compatible locally provisioned `unbabel-comet` or `sentence-transformers` installation, model files and any required base encoders. Provision only trusted weights and keep the process offline. Loading an untrusted checkpoint may execute code. No checkpoint is included, installed automatically or selected by default. Example for a previously approved local directory follows.

```bash
transaudit score-local --kind embedding --checkpoint ./models/encoder --model-id my-encoder-revision --report results/report.json --batch 4 --out scores.json
```

Use `--kind comet` for source, translation and reference or `--kind cometkiwi` for source and translation with a compatible local `.ckpt`. Embedding scores are cosine similarities of multilingual source and English target vectors. These adapters run separately on CPU, request offline model loading, exclude blank targets with explicit counts, and record the supplied revision, package version, cohort and per-candidate values. Assess coverage before comparing means. Compare only within a metric and checkpoint revision. Keep network access disabled at the host level for third-party libraries.

| Candidate for an offline study | Use and constraints |
| --- | --- |
| [WMT22 COMET DA](https://huggingface.co/Unbabel/wmt22-comet-da) | Reference-based. Model card lists Apache 2.0. Requires the encoder and compatible runtime. |
| [WMT22 COMETKiwi DA](https://huggingface.co/Unbabel/wmt22-cometkiwi-da) | Reference-free. Model card lists CC BY-NC-SA 4.0. Exclude from commercial deployment without appropriate rights. |
| [LaBSE](https://huggingface.co/sentence-transformers/LaBSE) | Cross-lingual similarity. Model card lists Apache 2.0. Similarity can miss polarity and numerical changes. |

Confirm the exact revision, base-encoder license and terms before using any weights. Broad Arabic support does not establish Saudi dialect quality. Benchmark on frozen dialect subsets, including negation and units, with approved labels. Measure latency and peak memory on the deployment CPU. Contracts were tested with injected scorers only. No live checkpoint scores are claimed.
