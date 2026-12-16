# Roadmap: <product or initiative>

Status: draft
Goal: <one sentence: the problem this solves and for whom>

> Features in priority order, grouped into releases. Each feature gets its own folder and its own
> `/sdd` cycle (spec → tasks → implement → validate). The first release is the MVP. Only the user
> approves this file (Status: approved + Approved-Hash from `assess-sdd-state.py --stamp`), and
> any edit needs their re-approval.

> Each feature names what it serves: `(serves: J1, M1)` with the journey and metric ids from
> discovery.md. A new product's first feature is the walking skeleton, marked `(skeleton)`.

## Release: MVP
- **walking-skeleton** — <the thinnest end-to-end path through J1: deployable, signed-in, logged,
  health-checked, with the shared cross-cutting pieces> (skeleton) (serves: J1)
- **<feature-name>** — <what a user can do once it ships> (serves: J1, M1) (after: walking-skeleton)

## Release: <v1.1>
- **<feature-name>** — <…> (serves: J2)

## How the features were derived
<Journey steps → capabilities → features, and the score that ordered them.>
| Feature | Journey steps covered | Value (1–3) | Effort (S/M/L) | Risk (L/M/H) | Release |
|---------|-----------------------|-------------|----------------|--------------|---------|
| <feature-name> | <J1: steps 1–3> | <3> | <M> | <H: partner API> | <MVP> |

## Not planned
<Ideas raised and deliberately left out, so they don't creep back in silently.>
- <idea: why not now>
