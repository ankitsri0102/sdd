# Discovery: <product or initiative>

Status: draft
Approved-Hash: <set at approval: Discovery-Hash from assess-sdd-state.py --stamp>
Owner: <who approves>
Date: <YYYY-MM-DD>

> The problem, the business case and the technical ground the roadmap and ADRs rest on. Facts carry
> their source (the user, a document, a measurement, a spike); guesses are marked (assumed). Only the
> user approves this file, and any edit needs their re-approval.

## Problem and evidence
<Who has what problem today, how they cope now, what it costs them, and how we know: tickets,
numbers, interviews, a regulation, a deadline. 3–6 sentences.>

## Users and stakeholders
| Who | Role | What they need from it | Decides / uses / operates / pays |
|-----|------|------------------------|----------------------------------|
| <persona or team> | <job> | <outcome> | <uses> |

## User journeys
<The end-to-end paths users take through the product, each a numbered list of steps. Mark the
one the MVP must make work end to end `(core)`. Roadmap features cite the journeys they serve.>
- J1 (core): <persona> <goal>: <step> → <step> → <step> → <outcome>
- J2: <…>

## Value and success metrics
- Value: <why this is worth building now; the outcome for the business>
- M1: <metric> from <baseline> to <target> by <date>, measured by <source>
- Guardrail: <metric that must not get worse, e.g. support tickets, cost per order>

## Alternatives and build vs buy
| Option | What it is | For | Against |
|--------|------------|-----|---------|
| Do nothing | <today's workaround> | <…> | <…> |
| Buy / SaaS | <product> | <…> | <cost, lock-in, fit> |
| Build | <…> | <…> | <…> |
Recommendation: <one line and the reason>

## Directions considered
<2–3 genuinely different product shapes (who it serves first, what it does, what it leaves out),
then the one chosen and why. The rest go under Not now.>
1. <direction>: <one line> — <trade-off>
Chosen: <direction> — <why>

## Scope
- In (MVP): <capabilities, which become roadmap features>
- Later: <capabilities for later releases>
- Not now: <ideas deliberately left out, and why>

## Non-functional requirements
<Numbers, not adjectives. Each is an NFR id that ADRs and specs cite.>
- NFR-01 Load: <users, requests/s, peak pattern>
- NFR-02 Latency: <p95 for the key action>
- NFR-03 Availability: <target, maintenance windows, RPO / RTO>
- NFR-04 Data: <volume and growth, retention, residency>
- NFR-05 Security: <authentication, authorisation model, secrets, audit trail>
- NFR-06 Accessibility, locales, devices: <…>

## Security, privacy and compliance
- Personal or sensitive data: <what, where it flows, who may see it>
- Regulations and policies: <GDPR, HIPAA, PCI DSS, SOC 2, internal: which apply and what they require>
- Main threats: <abuse case: mitigation>

## Data and system context
- Core entities: <name: key fields, owner, rough volume>
- Systems it talks to: <system: direction, protocol, owner, limits (rate, SLA)>
- Identity: <who signs in, through what>

## Organisation and constraints
- Team and skills: <who builds and runs it, what they already know>
- Run and hosting: <what ops can run, approved clouds and vendors, licence rules>
- Budget: <build and run cost limits>
- Dates: <deadlines and why they are fixed>

## Risks and assumptions
| Id | Risk or assumption | Likelihood / impact | Mitigation or how we test it |
|----|--------------------|---------------------|------------------------------|
| R1 | <…> | <M/H> | <spike S1, or a decision> |

## Feasibility spikes
<Only for unknowns that would change the plan. Throwaway code, time-boxed, outside the repository.>
- S1: <question> — time box <1h> — Result: <answer, with the evidence> | not run (assumed)

## Rough cost and effort
- Build: <MVP in weeks, team size>; Run: <monthly estimate and its main drivers>
- Confidence: <low / medium / high, and why>

## Open questions
- [NEEDS CLARIFICATION: <question>]
