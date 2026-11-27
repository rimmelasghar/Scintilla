<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/scintilla-logo-dark.png">
    <img src="docs/assets/scintilla-logo-light.png" alt="Scintilla" width="420">
  </picture>
</h1>

<p align="center"><strong>AI-ready, compliant access to Italian health data.</strong></p>

<p align="center">
  <img src="docs/assets/scintilla-cover.png" alt="Scintilla: an MCP gateway between AI clients and FHIR servers, with OAuth 2.1, policy and consent, de-identification and an audit trail" width="100%">
</p>

Scintilla is an MCP (Model Context Protocol) gateway that lets AI assistants and agents work safely with clinical data stored in HL7® FHIR® servers. It is built for the Italian healthcare system first: FSE 2.0, HL7 Italia profiles and on-premise deployment.

> *Scintilla* is Italian for "spark": a small spark from the fire.

---

## Why

Italy is moving its health data onto FHIR. FHIR is the standard for the national Electronic Health Record (Fascicolo Sanitario Elettronico 2.0) and is now required in new public health tenders. Hospitals, regions and software vendors want to put AI on top of that data, but:

- generic FHIR MCP servers expose raw CRUD operations built around US profiles
- patient data can't leave the hospital or the EU
- every AI access to health data has to be controlled, logged and explainable

Scintilla sits between the AI and the data and handles those three things.

## What it does

- **MCP server over any FHIR R4 endpoint**: HAPI FHIR, Medplum, Azure Health Data Services and others
- **Italian context**: support for HL7 Italia / FSE 2.0 profiles and Italian coding systems
- **Domain tools, not just CRUD**: patient summaries, lab histories, care-pathway (PDTA) status
- **Quality indicators**: computable measures (e.g. PNE-style indicators) evaluated with HL7 CQL (Clinical Quality Language) instead of LLM guesswork
- **Policy and audit layer**: role-based access, consent checks, de-identification before data reaches the model, and a full audit log of every AI query
- **Deploy where the data lives**: on-premise or EU-hosted; no patient data sent to third parties by default

## Architecture

<p align="center">
  <img src="docs/assets/scintilla-architecture.png" alt="Scintilla architecture: the MCP client gets an OAuth token from the identity provider and calls Scintilla over HTTPS. Each call passes error masking, request context, audit (to append-only PostgreSQL), rate limiting (Redis), authorization and a response size limit before reaching the governed read-only tools, which use the approved CQL measures, terminology and de-identification layers and call the FHIR R4 server and CQL engine with Scintilla's own service token." width="100%">
</p>

Every tool call goes through the middleware in order. The call is audited before any data access and again with its outcome; if the audit write fails, the call is denied. The client's token is never forwarded: Scintilla calls FHIR and the CQL engine with its own service credentials. FHIR content is treated as data, never as instructions. See [`docs/tools.md`](docs/tools.md) for what each tool returns and deliberately withholds, and [`docs/adr/`](docs/adr/) for the design decisions.

## Status

🚧 Early development. Not for use with real patient data yet. Development and demos use synthetic data generated with [Synthea](https://github.com/synthetichealth/synthea).

## Quickstart (synthetic data only)

```bash
uv sync
docker compose -f deploy/docker/compose.dev.yml up -d --build   # HAPI + Postgres + Redis + seed + Scintilla
curl http://127.0.0.1:8000/readyz
```

The dev stack listens on `127.0.0.1` only. It runs Scintilla with a dev static token (`dev-only-static-token-0001`) and loads fake patients from `deploy/docker/seed/`. Configuration is documented in [`.env.example`](.env.example) and the tools in [`docs/tools.md`](docs/tools.md).

```bash
uv run ruff check . && uv run mypy src
uv run pytest tests/unit tests/security    # fast suite
uv run pytest tests/integration            # needs the dev stack
```

## Roadmap

- [x] MCP server with core read tools over FHIR R4
- [x] Local dev stack: HAPI FHIR + Postgres + Redis + synthetic seed data (Docker Compose)
- [x] Audit log (append-only, hash-chained, FHIR AuditEvent export) and role-based access
- [x] De-identification layer (allowlisted projection, keyed pseudonyms, small-cell suppression)
- [ ] HL7 Italia / FSE 2.0 profile support (FSE consent and opposition semantics)
- [x] CQL engine integration and a first quality indicator (dev sample, not clinically validated)
- [ ] Deployment guide (on-prem / EU cloud) and GDPR documentation (DPIA template)

## Disclaimer

Scintilla is not a medical device and is not intended for diagnosis or treatment decisions. HL7® and FHIR® are registered trademarks of Health Level Seven International.

## License

TBD
