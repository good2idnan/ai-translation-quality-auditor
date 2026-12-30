# Roadmap

## Current state

Version 0.3.0 adds interactive local model selection to validation, regression testing and team review. See [verification](docs/verification.md) and [the pilot guide](docs/team.md).

## 4 · Independent validation and calibration

- Obtain authorized, de-identified Arabic–English feedback covering Saudi dialects, Modern Standard Arabic, code switching and long feedback. Commission independent bilingual assessments, document a taxonomy and adjudicate disagreements.
- Use the implemented group split and stratified template, grouping paraphrases before review. Include flagged and unflagged feedback, blank targets and reference-free inputs.
- Examine category precision, recall, F1, critical misses, reviewer agreement and coverage on the independent labels. Compare rules, local judge suggestions and human-assisted results on matched rows. Estimate uncertainty with clustering and sampling weights suitable for that study.
- Freeze the evaluation protocol and choose thresholds only after calibration. Synthetic tests verify behavior and cannot demonstrate production quality.

## 5 · Metrics and regression testing

- Before interpreting reference metric changes, examine the reference sample and source group sizes. Check interval stability on representative bilingual cohorts. The local parity tests use a separate batch implementation and synthetic examples.
- Assess multilingual embeddings, COMET and COMETKiwi checkpoints for Arabic dialect coverage, licensing and runtime requirements. Keep checkpoints optional, locally provisioned and independently reported.
- Freeze an approved cohort and choose any optional regression thresholds from independent evidence. Repeat the synthetic CPU benchmark and failure recovery trials on the intended two-core server.

## 6 · Team and commercial pilot

- Review governance, access control, retention, storage protection, backups, audit trails, incident recovery, model licenses and organizational approvals before considering sensitive data.
- Review role enforcement and workspace boundaries with the organization. Exercise PostgreSQL migrations and concurrent reviews on a disposable instance. Consider separate background workers when measurements justify them.
- Benchmark load, cancellation, recovery, resource ceilings and deployment support before offering a hosted product. No hosted-service or clinical-readiness claim is made for this release.
