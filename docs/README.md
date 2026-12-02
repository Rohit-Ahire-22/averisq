# Averisq Documentation Index

Welcome to the technical documentation for **Averisq**, an API reliability, synthetic monitoring, incident tracking, and public status-page platform built with FastAPI, PostgreSQL, and React.

Every document in this directory reflects the **implemented behavior verified directly in the source code**.

---

## Documentation Map

| Document | Audience | What It Covers |
|---|---|---|
| [Main README](../README.md) | All users & contributors | Project landing page, capabilities, stack, quick start, test commands, limitations |
| [System Architecture](architecture.md) | Engineers & reviewers | System overview, 8 Mermaid diagrams, backend/frontend layer architecture |
| [Backend & API Reference](backend-and-api.md) | Backend & API devs | Backend modules, lifespan, config vars, and full HTTP & WebSocket API reference |
| [Database & Security](database-and-security.md) | DB operators & security | ER diagram, tables, indexes, Alembic chain (`e5c9a7b1d3f2` head), security controls |
| [Reliability & Monitoring](reliability-and-monitoring.md) | Reliability engineers | Scheduler, durable queue, evaluator, notifications, WebSockets, retention, analytics, status cache |
| [Frontend & Development](frontend-and-development.md) | Frontend & local devs | React 19/Vite 8 architecture, routing, WebSocket client, local setup, testing, troubleshooting |
| [Deployment Guide](deployment.md) | Operators | Prerequisites, Docker Compose stack, production checklist, migrations, limitations |
| [Owner Learning Guide](owner-learning-guide.md) | Project owner | End-to-end walkthrough from scheduled check to UI toast + core concurrency patterns |

---

## Supporting Root Files

- [compose.yaml](../compose.yaml) — Isolated Docker Compose stack (`api`, `db`, `migrate`).
- [DOCKER.md](../DOCKER.md) — Detailed Docker Compose setup and troubleshooting guide.
- [backend/.env.example](../backend/.env.example), [frontend/.env.example](../frontend/.env.example), [.env.docker.example](../.env.docker.example) — Placeholder-only environment templates.
