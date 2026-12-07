# Changelog

All notable changes to Scintilla are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). Until 1.0, minor versions may contain breaking changes; they are called out under **Changed**.

## [Unreleased]

## [0.1.1] - 2026-12-07

First release with published packages.

### Added
- Release workflow (`.github/workflows/release.yml`). On a version tag it runs the full CI, builds the image, fails on fixable HIGH or CRITICAL vulnerabilities (Trivy), generates a CycloneDX SBOM, signs the image and attests the SBOM with keyless cosign, pushes the image to `ghcr.io/rimmelasghar/scintilla`, pushes the Helm chart to `oci://ghcr.io/rimmelasghar/charts/scintilla`, and creates the GitHub Release.

### Changed
- The container image applies Debian security updates at build time (fixes HIGH findings in PAM, zstd and zlib from the base image).
- The Helm chart's default image is now `ghcr.io/rimmelasghar/scintilla`.

## [0.1.0] - 2026-12-07

First release. Ready for evaluation and pilots. Real patient data is for a deploying organisation that has completed [docs/go-live-checklist.md](docs/go-live-checklist.md).

### Added
- **MCP server** (FastMCP 4.2.6, Streamable HTTP) with eight read-only tools: `find_patient`, `get_patient_summary`, `get_lab_history`, `get_conditions`, `get_medications` (prescriptions and medication statements), `get_encounters`, `list_quality_measures`, `evaluate_quality_measure`.
- **Authentication:** OAuth 2.1 resource server (JWT via JWKS, audience binding, asymmetric algorithms only) and a dev-only static token that can't be enabled outside dev.
- **Authorization:** deny-by-default policy engine, role → purpose → disclosure level, CareTeam-based care relationship, and FSE 2.0 consent (opposition by purpose, oscuramento, opt-in consultation consent) (ADR-0010).
- **De-identification:** per-tool field allowlists, versioned keyed pseudonyms, date generalisation, small-cell suppression, labels from Scintilla's own terminology tables.
- **Audit:** append-only, hash-chained PostgreSQL trail that fails closed, with chain verifier and FHIR AuditEvent export (ADR-0004, ADR-0007).
- **FHIR access:** hardened client (origin-pinned paging, no redirects, caps), with service credentials by client secret or SMART Backend Services `private_key_jwt` (ADR-0002, ADR-0011).
- **Quality measures:** approved registry with Library hash checks, `draft`/`validated` gate, cohort-based validation harness, draft PNE-style indicators (ADR-0005, ADR-0013).
- **Regional profiles:** HL7 Italia / FSE identifier and code-system mappings with a conformance probe; production refuses unconfirmed mappings (ADR-0012).
- **Hardening:** Redis rate limiting shared across replicas (ADR-0008), strict Host/Origin validation (ADR-0009), log redaction, opaque errors with correlation IDs.
- **Deployment:** Dockerfile, dev and production Docker Compose, a hardened Helm chart verified on Kubernetes 1.36 (Helm 3 and 4), a local Kubernetes trial (`deploy/helm/examples/local/`), deployment and self-hosting guides, go-live checklist, DPIA and Art. 30 templates, load-test script.
- **Project:** Apache-2.0 license, `CONTRIBUTING.md`, `SECURITY.md`, this changelog, pull request and issue templates, and a README "Responsible use" section (deployers are data controllers).

[Unreleased]: https://github.com/rimmelasghar/Scintilla/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/rimmelasghar/Scintilla/releases/tag/v0.1.1
[0.1.0]: https://github.com/rimmelasghar/Scintilla/releases/tag/v0.1.0
