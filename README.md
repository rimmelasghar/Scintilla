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

```mermaid
flowchart TB
    idp["Identity provider<br/><small>Keycloak · Entra ID · SSO</small>"]
    client["MCP client<br/><small>Claude · agents · vendor apps</small>"]
    pg[("PostgreSQL<br/><small>audit · append-only, hash-chained</small>")]
    redis[("Redis<br/><small>rate-limit counters, no PHI</small>")]

    idp -. "OAuth 2.1 bearer token (JWT)" .-> client
    client -- "MCP over HTTPS" --> mask

    subgraph scintilla["Scintilla · FastMCP 4.2.6"]
        direction TB
        subgraph pipeline["Middleware, outermost first"]
            direction LR
            mask["Error masking<br/><small>opaque errors, correlation id</small>"]
            ctx["Request context<br/><small>principal from verified JWT</small>"]
            audit["Audit<br/><small>attempt + outcome, fails closed</small>"]
            rl["Rate limit<br/><small>token bucket per principal</small>"]
            authz["Authorization<br/><small>deny by default · care team · consent</small>"]
            resp["Response limit<br/><small>size cap</small>"]
            mask --> ctx --> audit --> rl --> authz --> resp
        end
        tools["Governed tools<br/><small>8 read-only tools, typed in and out</small>"]
        subgraph domain["Domain layer, used by tools"]
            direction LR
            cqlreg["Approved measures<br/><small>CQL registry, SHA-256 checked</small>"]
            term["Terminology<br/><small>LOINC · SNOMED CT · ICD-9-CM · ATC</small>"]
            deid["De-identification<br/><small>allowlists · HMAC pseudonyms · small-cell suppression</small>"]
        end
        resp --> tools
        tools --> domain
    end

    audit -- "insert only" --> pg
    rl -- "counters" --> redis
    tools -- "own service token" --> fhir["FHIR R4 server<br/><small>HAPI · Medplum · Azure Health Data</small>"]
    cqlreg -- "approved measures only" --> cql["CQL engine<br/><small>HAPI clinical reasoning · $evaluate-measure</small>"]

    classDef ext fill:#0f1a30,stroke:#4a5878,color:#e9edf5
    classDef core fill:#1c2640,stroke:#33415f,color:#e9edf5
    classDef key fill:#1c2640,stroke:#f2703f,stroke-width:2px,color:#e9edf5
    class idp,client,pg,redis,fhir,cql ext
    class mask,ctx,rl,resp,cqlreg,term,deid core
    class audit,authz,tools key
    style scintilla fill:#141c30,stroke:#f2703f,stroke-width:2px,color:#f2703f
    style pipeline fill:#141c30,stroke:#33415f,color:#a3adc2
    style domain fill:#18213a,stroke:#3a4870,stroke-dasharray:4 4,color:#a3adc2
```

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
