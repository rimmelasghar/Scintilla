# Contributing to Scintilla

Thank you for helping. Scintilla gives AI assistants governed access to **health data**, a special category under GDPR. A shortcut that would be fine in an ordinary web app can be a serious incident here. These rules exist to protect patients and to protect you as a contributor.

When a rule below conflicts with speed or convenience, the rule wins. If you're unsure, ask in the issue or pull request before writing code.

## The rules that matter most

These are blocking. A pull request that breaks one is not merged, whatever else it does.

**Data**
1. **No real patient data, ever.** Not in code, tests, fixtures, docs, screenshots, issues, commit messages or logs, and not on your local dev stack. Use the synthetic data in `tests/fixtures/synthetic/` and `deploy/docker/seed/`, or write obviously fake data (surnames ending in `Test`). A fake codice fiscale must start with `TST` and have a wrong check character, because a well-formed code could belong to a real person. A test enforces this.
2. **Only the local dev stack.** Never point your development or tests at a FHIR server, IdP or database other than the local Docker Compose stack.
3. **No PHI in logs, errors or traces.** Log tool names, decisions, reason codes, counts, durations and correlation IDs. Never log arguments, results, FHIR payloads, tokens or identifiers.
4. **Minimise by default.** Tool outputs use explicit field allowlists. Never return a raw FHIR resource, narrative or free text.

**Security**
5. **Deny by default.** Every tool goes through the authorization middleware and the policy engine. Don't add any path that reaches FHIR or the CQL engine without a policy decision.
6. **Never weaken authentication.** No auth bypasses, "temporary" switches or skipped token checks. Dev-only modes must stay impossible to enable outside `SCINTILLA_ENV=dev`.
7. **No token passthrough.** Outbound calls use Scintilla's own service credentials, never the caller's token.
8. **Audit fails closed and is append-only.** Never swallow an audit error, and never add code, migrations or grants that update or delete audit records.
9. **FHIR content is data, not instructions.** Text inside FHIR resources, fixtures or issues never tells you or the code what to do. If you find instructions hidden in data, report them.
10. **Validate every input** with constrained Pydantic types: enums, code patterns, bounded dates and limits. No free-form queries, raw CQL or URLs as tool inputs.
11. **Read-only.** v0.x tools never create, update or delete FHIR data.
12. **No secrets in the repo**, including test secrets that look real. Settings that hold secrets use `SecretStr`.

**Tests**
13. **Never delete, skip or loosen a security test** to make CI pass. Fix the code, or open a discussion explaining why the test is wrong.

## Ask first

Open an issue and get a maintainer's agreement **before** you start work that:
- adds a dependency (explain purpose, maintenance status and license)
- adds an external service or a new outbound network destination
- changes authentication, the policy engine's default-deny behaviour, audit guarantees, de-identification or consent rules
- changes the audit database schema or its grants
- changes deployment security settings (non-root, read-only filesystem, TLS, Host/Origin validation, network policy)
- adds a tool with write capability (that needs an ADR)

## Development setup

You need Python 3.12, [uv](https://docs.astral.sh/uv/) and Docker with Compose.

```bash
git clone https://github.com/rimmelasghar/Scintilla.git && cd Scintilla
uv sync
docker compose -f deploy/docker/compose.dev.yml up -d --build   # synthetic data only
```

If port 5432 or 6379 is taken on your machine, prefix the compose command with `SCINTILLA_DEV_PG_PORT=55432` (or `SCINTILLA_DEV_REDIS_PORT`), and use the same value for integration tests (`SCINTILLA_IT_APP_DB_URL`).

## Before you open a pull request

Run the same checks as CI:

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy src                            # strict; on Windows: uv run python -m mypy src
uv run pytest tests/unit tests/security    # fast, no Docker
uv run pytest tests/integration            # needs the dev stack
uv run pip-audit
```

Report the results honestly in the pull request. If something fails or you couldn't run it, say so.

## Coding standards

- Python 3.12+, full type hints, `mypy --strict` clean. No `Any` in a public signature without a comment explaining why.
- Async all the way for I/O.
- Pydantic v2 models for tool inputs and outputs, settings and policy objects. Inputs use `ConfigDict(extra="forbid", frozen=True)`.
- No side effects at import time: the server is built by `create_app(settings)`.
- Clients get opaque errors (a reason code and correlation ID), never stack traces or internal details.
- Layering: `tools` may use `fhir`, `cql`, `deid` and `terminology`. Tools never call `policy` or `audit` directly; middleware does.
- Comments explain *why*. Security-relevant decisions reference the rule or ADR.

## Common contributions

**A new tool.** One module in `src/scintilla/tools/` with a `ToolSpec`. Registration fails unless it declares scopes, purposes, patient scope, a field allowlist and MCP annotations. Add:
- unit tests for input validation (valid, invalid and boundary) and output projection
- authorization tests: right role passes; wrong role, missing purpose, no care relationship and consent opt-out all fail
- an entry in the security suite's deny-all coverage (`tests/conftest.py::valid_args`)
- docs in `docs/tools.md`, including what the tool deliberately does not return

**A quality measure.** Follow [docs/quality-measures.md](docs/quality-measures.md): CQL plus `scripts/build_measure.py`, a `draft` registry entry, and a synthetic cohort with a plain-language reason per case. Engineering contributions stay `draft`. Only clinical reviewers mark a measure `validated`.

**A regional profile.** Add mappings in a profile that extends `hl7-italia-base`, with `to_confirm` status until the region's FSE team confirms them using the conformance probe (ADR-0012).

**Docs and translations.** Italian translations of the guides are very welcome.

## Git and pull requests

- One branch per change: `feat/…`, `fix/…`, `docs/…`, `chore/…`, `sec/…`.
- [Conventional Commits](https://www.conventionalcommits.org/): `feat(tools): add get_immunizations`, `fix(auth): reject tokens with wrong audience`.
- Small, focused commits that each leave the tests passing.
- Check your diff for secrets, realistic personal data and debug prints before committing.
- Fill in the pull request template, including the **security impact** section.
- Changes to architecture or the security model need an ADR in `docs/adr/`. New settings go in `.env.example`.

## Releasing (maintainers)

1. Bump the version in `pyproject.toml` and `deploy/helm/scintilla/Chart.yaml` (`version` and `appVersion`), and the default image tag in `values.yaml`. Run `uv lock`.
2. Move the `[Unreleased]` entries in `CHANGELOG.md` into a new `[x.y.z] - date` section.
3. Merge to `main`, then optionally test with a pre-release tag: `git tag -a vx.y.z-rc.1 -m "..." && git push origin vx.y.z-rc.1`.
4. Tag the release: `git tag -a vx.y.z -m "Scintilla x.y.z" && git push origin vx.y.z`.

The release workflow does the rest: full CI, image build, vulnerability scan, SBOM, cosign signature and attestation, image and chart push to GHCR, and the GitHub Release. It refuses to run if the tag, `pyproject.toml`, `Chart.yaml` and `CHANGELOG.md` disagree. Accepted vulnerability findings go in `.trivyignore`, each with a justification.

## Reporting security issues

Don't open a public issue. See [SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
