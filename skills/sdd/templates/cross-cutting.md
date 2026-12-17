# Cross-cutting concerns: <product or project>

<!-- docs/sdd/cross-cutting.md. How this product handles the concerns every feature touches, decided
     once so features don't each reinvent them. New product: write it after the ADRs and show it to the
     user with them; the walking skeleton builds the shared pieces. Existing code: write it from the code,
     as it is done today. Every spec says which concerns it touches; the plan auditor and the final
     reviewer check each feature against this file. A concern that doesn't apply says `n/a — <why>`. -->

| Concern | Standard (what every feature does) | Shared piece (module, library, service) | How it is checked | Source |
|---------|------------------------------------|------------------------------------------|-------------------|--------|
| Authentication | <e.g. OIDC via the company IdP; every endpoint authenticated except /health> | <src/auth/> | <test: unauthenticated call → 401> | <ADR-0004> |
| Authorisation | <role or attribute checks, deny by default, enforced in the service layer> | <…> | <test per role> | <NFR-05> |
| Input validation | <validate at the boundary with schemas; reject, don't sanitise> | <…> | <test: invalid input → 400 with field errors> | |
| Error handling | <error type hierarchy, mapping to responses, no stack traces to clients> | <…> | <…> | |
| Logging | <structured JSON, request id on every line, levels, no personal data or secrets> | <…> | <review + a log assertion test> | |
| Metrics and tracing | <RED metrics per endpoint, trace propagation, naming> | <…> | <…> | <ADR-…> |
| Health and readiness | <liveness and readiness endpoints, what readiness checks> | <…> | <smoke test> | |
| Configuration and secrets | <env vars, a config module validated at start; secrets from the vault, never in the repo> | <…> | <start fails on missing config> | |
| Audit trail | <who did what to which record, when; append-only; retention> | <…> | <…> | <regulation> |
| Data privacy and retention | <personal data inventory, masking, deletion on request, retention periods> | <…> | <…> | <NFR-04> |
| Performance | <budgets per action, pagination limits, caching rules> | <…> | <load test command> | <NFR-01, NFR-02> |
| Resilience | <timeouts on every outbound call, retries with backoff only when idempotent, circuit breaking> | <…> | <…> | <NFR-03> |
| API and data compatibility | <versioning, additive changes, migration rules (expand → migrate → contract)> | <…> | <contract tests> | |
| Accessibility | <WCAG 2.2 AA; keyboard and screen-reader checks> | <…> | <automated a11y check in CI> | |
| Internationalisation | <locales, time zones in UTC at rest, currency handling> | <…> | <…> | |
| Build, CI and environments | <pipeline stages, environments, how a change reaches production, rollback> | <…> | <pipeline green> | <ADR-…> |
| Model calls (LLM) | <endpoint, key and model from env vars; batched, structured calls; cache by input hash; tokens and model reported per run; keys never logged> | <…> | <cost report within budget> | |
| Testing levels | <unit / integration / end-to-end split, test data, what runs in CI> | <…> | <…> | |
