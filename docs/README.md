# Averisq Documentation Index

Welcome to the technical documentation for **Averisq**, an API reliability, synthetic monitoring, incident tracking, and public status-page platform built with FastAPI, PostgreSQL, and React.

Every document in this directory reflects the **implemented behavior verified directly in the source code**.

---

## Documentation Map

| Document | Audience | What It Covers |
|---|---|---|
| [Main README](../README.md) | All users & contributors | Project landing page, capabilities, stack, quick start, test commands, limitations |
| [System Architecture](architecture.md) | Engineers & reviewers | System overview, 8 Mermaid diagrams, backend/frontend layer architecture |
| [Database & Migrations](database-and-migrations.md) | DB operators & engineers | ER diagram, tables, constraints, Alembic chain (`30877432d102` head), migration safety |
| [Security Controls](security.md) | Security reviewers | Implemented security controls, threat model, production deployment recommendations |
| [API Reference](api-reference.md) | Backend & API devs | Full HTTP/WebSocket API reference, endpoint tables, common error codes |
| [Reliability & Workers](reliability.md) | Reliability engineers | Scheduler, durable queue, evaluator, notifications, WebSockets, retention, analytics, status cache |
| [Deployment Guide](deployment.md) | Operators | Prerequisites, Docker Compose stack, production checklist, migrations, limitations |
| [Architecture Decision Records](adrs/adr-index.md) | Engineers | ADR 0001–0007: durable queue, SSRF-safe checks, analytics completeness, WS topology, OAuth cookie path, WS queue overflow, injected retry time |

---

## Supporting Root Files

- [compose.yaml](../compose.yaml) — Isolated Docker Compose stack (`api`, `db`, `migrate`).
- [DOCKER.md](../DOCKER.md) — Detailed Docker Compose setup and troubleshooting guide.
- [backend/.env.example](../backend/.env.example), [frontend/.env.example](../frontend/.env.example), [.env.docker.example](../.env.docker.example) — Placeholder-only environment templates.
