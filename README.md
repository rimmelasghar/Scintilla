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

Scintilla is a [Model Context Protocol](https://modelcontextprotocol.io) (MCP) server. AI assistants and agents use it to read clinical data from HL7® FHIR® R4 servers through governed tools. Scintilla checks who is asking, on whose behalf, for what purpose and about which patient. It returns only the fields that purpose needs and records every call in a tamper-evident audit trail. It is built for the Italian health system first (FSE 2.0, Italian terminology, on-premise deployment) and runs entirely inside your own infrastructure.

> *Scintilla* is Italian for "spark": a small spark from the fire.

---

## Contents

- [Why Scintilla](#why-scintilla)
- [Features](#features)
- [Architecture](#architecture)
- [MCP tools](#mcp-tools)
- [Security model](#security-model)
- [Quickstart](#quickstart)
- [Connecting an MCP client](#connecting-an-mcp-client)
- [Access tokens](#access-tokens)
- [Configuration](#configuration)
- [Running in production](#running-in-production)
- [Operations](#operations)
- [Development](#development)
- [Project layout](#project-layout)
- [Status and roadmap](#status-and-roadmap)
- [Responsible use](#responsible-use)
- [Documentation](#documentation)
- [Disclaimer](#disclaimer)

## Why Scintilla

Italy is moving its health data onto FHIR. FHIR is the standard behind the national Electronic Health Record (Fascicolo Sanitario Elettronico 2.0), and new public health tenders now require it. Hospitals, regions and software vendors want to put AI on top of that data, but:

- generic FHIR MCP servers expose raw create/read/update/delete operations built around US profiles
- patient data can't leave the hospital or the EU
- every AI access to health data has to be controlled, logged and explainable (GDPR Art. 9 special-category data)

Scintilla sits between the AI and the data and handles all three.

## Features

- **Task-shaped, read-only tools.** Lab history, conditions, medications, encounters, a patient summary, an exact patient lookup and quality measures. There are no free-form FHIR queries, no raw CQL and no write operations.
- **OAuth 2.1 resource server.** Scintilla validates JWTs from your identity provider (Keycloak, Entra ID, regional SSO): signature, issuer, audience, expiry, scopes, and asymmetric algorithms only. It never forwards the caller's token.
- **Deny-by-default policy.** Every call needs the right scope, role and declared purpose of use, plus an active care relationship (FHIR `CareTeam`).
- **FSE 2.0 consent.** Patient opposition (overall or for specific purposes), *oscuramento* of individual records, codes or confidentiality labels (hidden without a trace), and an optional opt-in mode that requires an explicit consultation consent.
- **Data minimisation.** Each tool returns only the fields on its allowlist. Narrative and free text are never returned, and labels come from Scintilla's own terminology tables, not from FHIR text fields. Outside treatment, identifiers become keyed pseudonyms and dates are generalised.
- **Tamper-evident audit.** Every call, allowed or denied, is written to append-only PostgreSQL in a SHA-256 hash chain. If the audit write fails, the call is denied. Records export as FHIR `AuditEvent`s.
- **Quality indicators computed by an engine, not the LLM.** Only CQL measures in an approved registry can run, each checked against a recorded hash first. Results are aggregate counts with small-cell suppression.
- **Italian context.** Codice fiscale lookup; LOINC, SNOMED CT, ICD-9-CM, ATC and RxNorm codes with Italian and English labels.
- **Deploy where the data lives.** On-premise or EU cloud, in a non-root container with a read-only filesystem. Scintilla calls no services it doesn't operate itself, and it hosts and calls no LLM.

## Architecture

<p align="center">
  <img src="docs/assets/scintilla-architecture.png" alt="Scintilla architecture: the MCP client gets an OAuth token from the identity provider and calls Scintilla over HTTPS. Each call passes error masking, request context, audit (to append-only PostgreSQL), rate limiting (Redis), authorization and a response size limit before reaching the governed read-only tools, which use the approved CQL measures, terminology and de-identification layers and call the FHIR R4 server and CQL engine with Scintilla's own service token." width="100%">
</p>

Every tool call passes through the middleware in the order shown:

1. **Error masking** gives clients an opaque reason code and a correlation ID, never internal details.
2. **Request context** builds the caller's identity from the verified token.
3. **Audit** writes an *attempt* record before anything else happens and an *outcome* record afterwards.
4. **Rate limit** applies a token bucket per caller, shared across replicas through Redis.
5. **Authorization** validates the input and asks the policy engine for a decision.
6. **Response limit** caps the size of the result.

Only then does the tool run. Built on [FastMCP](https://gofastmcp.com) 4.2.6 (pinned) and Python 3.12.

## MCP tools

All tools are read-only (`readOnlyHint: true`, `idempotentHint: true`, `openWorldHint: false`) and take a required `purpose_of_use`. The purpose must be one your token grants, and it can only narrow what the token allows.

| Tool | What it returns | Scope | Roles → disclosure level |
|---|---|---|---|
| `find_patient` | The FHIR patient id for an exact codice fiscale. It answers only when you have a care relationship with that patient, and "no match" looks the same whether the person doesn't exist or isn't yours. | `scintilla.read` | clinician (`TREAT`) |
| `get_patient_summary` | Gender, birth date (year only when pseudonymised), deceased flag, up to 20 active conditions, allergies and prescriptions | `scintilla.read` | clinician → identified · researcher → pseudonymised |
| `get_lab_history` | Lab results by LOINC code and date range: value, UCUM unit, interpretation, date, status | `scintilla.read` | clinician → identified · researcher → pseudonymised |
| `get_conditions` | Problem list (ICD-9-CM, ICD-10, SNOMED CT), clinical status, onset and abatement | `scintilla.read` | clinician → identified · researcher → pseudonymised |
| `get_medications` | Prescriptions and medication statements (ATC, RxNorm, SNOMED CT), status, date | `scintilla.read` | clinician → identified · researcher → pseudonymised |
| `get_encounters` | Encounter timeline: class, type, status, start and end | `scintilla.read` | clinician → identified · researcher → pseudonymised |
| `list_quality_measures` | The measures approved to run on this server | `scintilla.aggregate` | aggregate only |
| `evaluate_quality_measure` | Population counts and score for one approved measure over a period of up to 3 years, with small cells suppressed | `scintilla.aggregate` | aggregate only |

Every result carries a `provenance` block: source name, retrieval time, disclosure level, result count and a truncation flag. No tool ever returns narrative text, notes, free-text values, names, addresses, contact details or identifiers other than the patient id at identified level. Patient-scoped tools also require a care relationship and no consent opt-out. [`docs/tools.md`](docs/tools.md) lists every input constraint and every field each tool deliberately withholds.

## Security model

| Concern | Control |
|---|---|
| Authentication | JWT validation against your IdP's JWKS: `iss`, `aud` (= `SCINTILLA_PUBLIC_URL`), `exp`, required scope, asymmetric algorithms only |
| Confused deputy | No token passthrough. FHIR and the CQL engine are called with Scintilla's own credentials: a client secret or a SMART Backend Services signed assertion (`private_key_jwt`). |
| Authorization | Deny by default: scope → purpose → role → care relationship → consent. Any error in a check is a denial. |
| Patient choices (FSE 2.0) | Opposition blocks the purposes it names; obscured records are removed before projection, with no marker; optional opt-in consultation consent |
| Over-disclosure | Field allowlists, task-shaped tools, result caps, pseudonymisation and date generalisation below identified level |
| Enumeration | Exact-match lookup only, a care-relationship check, rate limits per caller, and an audit record for every attempt |
| Prompt injection via data | FHIR text is never returned; codes are format-checked; labels come from Scintilla's own tables |
| Audit tampering | INSERT/SELECT-only database role, triggers that reject UPDATE/DELETE/TRUNCATE for every role, a hash chain and a verifier |
| SSRF | No URL inputs. Pagination links must stay on the configured origin; redirects are off; every outbound call has a timeout. |
| DNS rebinding | Strict Host/Origin validation, which FastMCP turns off by default |
| Leakage via errors and logs | Opaque errors with a correlation ID; no identifiers in logs (tested); HTTP client URL logging suppressed; a redaction layer scrubs codici fiscali, tokens, patient references and e-mails from every log record, extras and tracebacks included |
| Arbitrary CQL | Approved registry only, the Library hash checked before each run, population reports only |

Each control is covered by the security test suite in [`tests/security/`](tests/security/). To report a vulnerability, contact the maintainers privately. Don't open a public issue.

## Quickstart

Requirements: [uv](https://docs.astral.sh/uv/), Docker with Compose, and Python 3.12+.

```bash
git clone https://github.com/rimmelasghar/Scintilla.git
cd Scintilla
uv sync
docker compose -f deploy/docker/compose.dev.yml up -d --build
curl http://127.0.0.1:8000/readyz        # {"status":"ready"}
```

This starts HAPI FHIR (with clinical reasoning), PostgreSQL, Redis, the audit migrations, a loader for **synthetic** seed patients, and Scintilla on `http://127.0.0.1:8000/mcp`. Every port binds to `127.0.0.1`. If port 5432 or 6379 is taken, set `SCINTILLA_DEV_PG_PORT` or `SCINTILLA_DEV_REDIS_PORT`.

The dev stack accepts the static token `dev-only-static-token-0001`. This dev-only mode can't be enabled outside `SCINTILLA_ENV=dev`. Seed patient `dev-patient-001` is in the dev practitioner's care team, `dev-patient-002` is not, and `dev-patient-003` has opted out.

## Connecting an MCP client

Scintilla speaks MCP over **Streamable HTTP** at `/mcp`, and every request needs an `Authorization: Bearer <token>` header.

**Claude Code**

```bash
claude mcp add --transport http scintilla http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer dev-only-static-token-0001"
```

**Any client that takes a URL and headers**

```json
{
  "mcpServers": {
    "scintilla": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer dev-only-static-token-0001" }
    }
  }
}
```

**Python (FastMCP client)**

```python
import asyncio
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport


async def main() -> None:
    transport = StreamableHttpTransport(
        "http://127.0.0.1:8000/mcp",
        headers={"Authorization": "Bearer dev-only-static-token-0001"},
    )
    async with Client(transport) as client:
        result = await client.call_tool(
            "get_lab_history",
            {
                "patient_id": "dev-patient-001",
                "loinc_codes": ["4548-4"],  # HbA1c
                "since": "2020-01-01",
                "purpose_of_use": "TREAT",
            },
        )
        print(result.structured_content)


asyncio.run(main())
```

In production, the client gets its token from your identity provider, and the token's audience must equal `SCINTILLA_PUBLIC_URL`.

## Access tokens

Scintilla reads these claims from a verified JWT. Claim names are configurable.

| Claim | Default name | Meaning |
|---|---|---|
| Subject | `sub` | The user or service; required |
| Scopes | `scope` | `scintilla.read` (required for every call), `scintilla.aggregate` (quality measures) |
| Roles | `roles` | IdP role names, mapped to `clinician`, `quality_analyst`, `researcher` or `vendor_app` by `SCINTILLA_AUTH__ROLE_MAPPING`. Unmapped roles grant nothing. |
| Purposes of use | `purpose_of_use` | Any of `TREAT`, `QUALITY`, `RESEARCH` |
| Practitioner | `fhir_practitioner` | The caller's FHIR `Practitioner` id, used for care-relationship checks |
| Organisation | `org` | Recorded in the audit trail |

Each role may act only under its own purpose: clinician → `TREAT`, quality analyst → `QUALITY`, researcher → `RESEARCH`. `TREAT` allows identified data. `QUALITY` and `RESEARCH` are capped at pseudonymised data, and the quality tools return aggregates only.

## Configuration

All settings are environment variables with the `SCINTILLA_` prefix, validated at startup. [`.env.example`](.env.example) documents every one. The most important:

| Variable | Purpose |
|---|---|
| `SCINTILLA_ENV` | `dev`, `staging` or `prod`. Anything other than `dev` enables the production checks below. |
| `SCINTILLA_PUBLIC_URL` | Canonical URL of the MCP endpoint; also the required token audience |
| `SCINTILLA_ALLOWED_HOSTS` / `_ORIGINS` | Extra Host header values and browser origins for the DNS-rebinding guard |
| `SCINTILLA_AUTH__ISSUER`, `__JWKS_URI`, `__ALGORITHM` | Your identity provider |
| `SCINTILLA_AUTH__ROLE_MAPPING` | JSON map from IdP role names to Scintilla roles |
| `SCINTILLA_FHIR__BASE_URL` | FHIR R4 server |
| `SCINTILLA_FHIR__AUTH_MODE`, `__TOKEN_URL`, `__CLIENT_ID`, `__SCOPE` | Scintilla's own FHIR service credentials: `client_credentials` (with `__CLIENT_SECRET`) or `private_key_jwt` (with `__PRIVATE_KEY`, `__KEY_ID`, `__SIGNING_ALGORITHM`) |
| `SCINTILLA_FHIR__MAX_PAGES`, `__MAX_RESOURCES`, `__MAX_PAGE_BYTES` | Caps on how much a single search can pull |
| `SCINTILLA_CQL__BASE_URL`, `__TIMEOUT_S`, `__REGISTRY_PATH` | CQL engine, execution cap and approved measure registry |
| `SCINTILLA_DB__URL` / `__MIGRATION_URL` | Audit database as the app role (runtime) and as the schema owner (migrations) |
| `SCINTILLA_REDIS__URL` | Shared rate-limit counters |
| `SCINTILLA_DEID__HMAC_KEY`, `__KEY_VERSION` | Pseudonymisation key (at least 32 characters, from a secret manager) and its version prefix |
| `SCINTILLA_PROFILE__PATH` | Regional HL7 Italia / FSE profile JSON. Every entry must be confirmed outside dev (ADR-0012). |
| `SCINTILLA_CONSENT__MODE`, `__CONSULTATION_CODE` | `opt_out` (default) or `opt_in`, and the Consent category your regional FSE uses for consultation consent |
| `SCINTILLA_DEID__SMALL_CELL_THRESHOLD` | k for small-cell suppression (default 10) |
| `SCINTILLA_LIMITS__REQUESTS_PER_SECOND`, `__BURST`, `__MAX_RESPONSE_BYTES` | Rate and response-size limits |

Secrets are `SecretStr` and never appear in logs, errors or `repr`.

## Running in production

Outside `SCINTILLA_ENV=dev`, Scintilla **refuses to start** if any of the following is true:

- auth isn't configured, or the dev static token or dev CQL flag is set
- the public, JWKS, FHIR, token or CQL URL isn't `https`
- FHIR service credentials, `SCINTILLA_DB__URL` or `SCINTILLA_REDIS__URL` are missing
- the HMAC key is missing, too short or a placeholder
- the JWT algorithm isn't asymmetric

Deployment checklist:

1. Build the image from [`deploy/docker/Dockerfile`](deploy/docker/Dockerfile). It's multi-stage, installs dependencies from `uv.lock`, runs as non-root (UID 10001) and works with a read-only root filesystem.
2. Put it behind a TLS-terminating reverse proxy (TLS 1.2+) that forwards an allowed `Host`.
3. Create the PostgreSQL app role, then run migrations as the schema owner: `python -m scintilla.audit.migrate`.
4. Register Scintilla as an OAuth client with your FHIR authorization server. For SMART Backend Services, register the public JWKS printed by `python -m scintilla.fhir.jwks`. Configure audience, roles and purpose claims for MCP clients with your IdP.
5. Inject secrets from your secret manager as environment variables. Never bake them into the image.
6. Point liveness at `/healthz` and readiness at `/readyz`. Neither needs auth or returns data.
7. Schedule `python -m scintilla.audit.verify` and feed `python -m scintilla.audit.export` into your SIEM.
8. Have your DPO review the deployment and complete a DPIA (GDPR Art. 35).

Self-hosting on a single Linux server with Docker Compose: [`docs/self-hosting.md`](docs/self-hosting.md). On Kubernetes: [`docs/deployment.md`](docs/deployment.md), with a hardened Helm chart in [`deploy/helm/scintilla`](deploy/helm/scintilla). Work through [`docs/go-live-checklist.md`](docs/go-live-checklist.md) before real patient data. GDPR templates: [DPIA](docs/compliance/dpia-template.md) and the [Art. 30 record](docs/compliance/records-of-processing.md).

## Operations

| Command | What it does |
|---|---|
| `python -m scintilla` | Start the server (Streamable HTTP) |
| `python -m scintilla.audit.migrate` | Apply audit schema migrations (Alembic) |
| `python -m scintilla.audit.verify` | Re-check the whole audit hash chain. Exits 1 and reports the first broken record if it finds tampering. |
| `python -m scintilla.audit.export` | Stream the audit trail as FHIR `AuditEvent` NDJSON |
| `python -m scintilla.profiles.probe` | Report which identifier and code-system URIs a region's test FHIR server uses (counts only), to confirm the regional profile |
| `python -m scintilla.cql.validate` | Run each quality measure against its synthetic validation cohort (dev stack only) |
| `python -m scintilla.fhir.jwks` | Print the public JWKS for SMART Backend Services registration |
| `GET /healthz` | Liveness |
| `GET /readyz` | Readiness of FHIR, the audit DB and Redis. Lists failing components by name only. |

## Development

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy src                            # strict
uv run pytest tests/unit tests/security    # fast suite, no Docker needed
uv run pytest tests/integration            # needs the dev stack
uv run pip-audit
```

The suite runs FHIR mocked with `respx` and the server through FastMCP's in-memory client. The security tests cover:

- every tool under an always-deny policy (zero outbound calls)
- the full authorization matrix
- injected-instruction fixtures scanned in tool output, logs and audit records
- audit write failures denying the call
- unsafe production settings stopping startup
- the HTTP guards
- a check that every codice fiscale in the repo is fake

Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md) first. In short: synthetic data only, never weaken a security test, and ask before changing auth, policy, audit or dependencies.

## Project layout

```
src/scintilla/
├── app.py            # create_app(settings): server factory, middleware order
├── config.py         # settings and production safety checks
├── auth/             # JWT verifier, principal from claims
├── policy/           # deny-by-default engine, CareTeam and Consent checks
├── middleware/       # error masking, context, audit, rate limit, authorization
├── tools/            # one module per tool domain
├── fhir/             # hardened FHIR client, service credentials, query builders
├── cql/              # approved measure registry and CQL engine adapter
├── deid/             # projection, pseudonyms, sanitisation
├── terminology/      # code tables with Italian and English labels
├── audit/            # in-memory and Postgres stores, migrations, verify, export
└── health.py         # /healthz and /readyz
deploy/docker/        # Dockerfile, dev compose stack, synthetic seed data
docs/                 # tool reference, ADRs, diagrams
tests/                # unit, security and integration suites
```

## Status and roadmap

**Version 0.1: feature-complete for its first release, and ready for pilots.** The software side of going live is done. What remains for real patient data is each deploying organisation's own approvals.

| Use | Ready? |
|---|---|
| Evaluation and demos with synthetic data (laptop, Docker Compose, Kubernetes) | **Yes** |
| A pilot on a hospital's or region's staging environment with test data | **Yes**: follow [docs/self-hosting.md](docs/self-hosting.md) or [docs/deployment.md](docs/deployment.md) |
| Production with real patient data | **Yes, once the deploying organisation completes [docs/go-live-checklist.md](docs/go-live-checklist.md)**: its DPIA, penetration test, regional profile confirmation and clinical validation of any measure it enables. Scintilla enforces the last two: in production it won't start with an unconfirmed profile and won't run draft measures. See [Responsible use](#responsible-use). |

**Done in 0.1**
- [x] Eight read-only MCP tools over FHIR R4, including medication statements and referenced medications
- [x] OAuth 2.1 resource server; SMART Backend Services (`private_key_jwt`) for FHIR service auth; no token passthrough
- [x] Deny-by-default policy with role, purpose, care-relationship and consent checks
- [x] FSE 2.0 consent: opposition by purpose, oscuramento without a trace, opt-in consultation consent
- [x] De-identification: allowlisted projection, keyed pseudonyms, small-cell suppression, log redaction
- [x] Append-only, hash-chained, fail-closed audit, with FHIR `AuditEvent` export
- [x] Regional HL7 Italia / FSE profiles with a conformance probe (ADR-0012)
- [x] Quality measures: approved registry, clinical validation gate and cohort harness (ADR-0013); draft PNE-style indicators
- [x] Redis rate limiting, Host/Origin guard, readiness checks
- [x] Docker image, dev and production Compose, Helm chart tested on Kubernetes, CI with security gates
- [x] Self-hosting and Kubernetes guides, go-live checklist, DPIA and Art. 30 templates, load-test script

**Done by each deploying organisation** (no code needed)
- [ ] Confirm the regional profile with the region's FSE team using the probe report
- [ ] Clinical sign-off for each quality measure it enables ([docs/quality-measures.md](docs/quality-measures.md))
- [ ] DPIA, penetration test and the rest of [docs/go-live-checklist.md](docs/go-live-checklist.md)

**Next** (contributions welcome)
- [ ] Reference Keycloak setup with SPID/CIE federation notes and claim mappers
- [ ] Practitioner lookup from the codice fiscale claim (SPID/CIE identities)
- [ ] Alerts on repeated access to the same patient
- [ ] Prometheus metrics endpoint
- [ ] Italian translation of the guides
- [ ] More PNE indicators, and admission-based counting with PNE exclusions

## Responsible use

Scintilla is open-source software, provided "as is" under the Apache License 2.0, without warranty. The project publishes software; it doesn't process anyone's health data.

**Each organisation that deploys Scintilla with real patient data is the data controller** (or a processor acting for one) and is responsible for:
- a lawful basis under GDPR Art. 6 and 9, and a DPIA approved by its DPO (Art. 35)
- its own security assessment and penetration test of the deployment
- choosing and contracting the AI client and model that will see the minimised data
- confirming its regional profile and validating every quality measure it enables
- everything in [docs/go-live-checklist.md](docs/go-live-checklist.md)

Scintilla enforces part of this itself. In production it refuses to start with an unconfirmed regional profile, and it runs only clinically validated measures. Contributors and maintainers never use real patient data, including in local development.

## Documentation

- [`docs/tools.md`](docs/tools.md): every tool's inputs, outputs, scopes, purposes and withheld fields
- [`docs/self-hosting.md`](docs/self-hosting.md): single-server production install with Docker Compose
- [`docs/deployment.md`](docs/deployment.md) and [`docs/go-live-checklist.md`](docs/go-live-checklist.md): Kubernetes deployment and going live
- [`docs/compliance/`](docs/compliance/): DPIA and Art. 30 templates
- [`docs/adr/`](docs/adr/): architecture decision records (framework, no token passthrough, read-only tools, audit, CQL, rate limiting, migrations, Host/Origin guard)
- [`.env.example`](.env.example): every configuration option
- [`CONTRIBUTING.md`](CONTRIBUTING.md), [`SECURITY.md`](SECURITY.md), [`CHANGELOG.md`](CHANGELOG.md)

## Disclaimer

Scintilla is not a medical device. It is not intended for diagnosis or treatment decisions, and it makes no clinical recommendations. Each deployment needs review by the operator's DPO and legal counsel. HL7® and FHIR® are registered trademarks of Health Level Seven International.

## License

Apache License 2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
