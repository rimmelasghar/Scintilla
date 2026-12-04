# Go-live checklist

Every item must be done and signed off before Scintilla touches real patient data. Items marked **(external)** can't be completed in this repository; they need people outside the engineering team.

## Security

- [ ] **(external)** Independent penetration test of the deployed system: MCP endpoint, auth, Host/Origin guard, rate limits and the audit store. Findings fixed or formally accepted.
- [ ] **(external)** Code review of the security-critical modules (`auth/`, `policy/`, `middleware/`, `audit/`, `deid/`, `fhir/`) by someone other than the authors.
- [ ] Image scanned (for example with Trivy): no unaccepted HIGH or CRITICAL findings. SBOM (CycloneDX) archived.
- [ ] `pip-audit` and `gitleaks` clean in CI on the release commit.
- [ ] Image deployed by digest. GitHub Actions pinned by SHA (done in the repo).
- [ ] TLS 1.2+ at the ingress. The certificate chain and HSTS checked.
- [ ] NetworkPolicy egress limited to the real FHIR, IdP, token, PostgreSQL and Redis addresses.
- [ ] Secrets only in the secret manager, never in Git, values files or CI logs. Rotation procedure written.
- [ ] `SCINTILLA_ENV=prod` and the pod starts, which proves the production safety checks passed.

## Identity and access

- [ ] **(external)** End-to-end test against the real IdP: audience binding, expired token, wrong audience, missing scope, unmapped role.
- [ ] Role mapping reviewed with the data controller. Each role grants the minimum disclosure level its purpose needs.
- [ ] `fhir_practitioner` claim populated for clinicians. Care-relationship data (`CareTeam`) present in the FHIR server, or an alternative checker agreed (ARCHITECTURE §14).
- [ ] FHIR service account granted read-only system scopes.

## Patient choices (FSE 2.0)

- [ ] **(external)** Run `python -m scintilla.profiles.probe` against the region's test server. The regional FSE team reviews the report and confirms the regional profile (`confirmed_by` filled in). Scintilla won't start in `prod` until every entry is confirmed.
- [ ] **(external)** The regional FSE confirms how opposition, oscuramento and consultation consent appear as FHIR `Consent` resources (the probe lists the shapes), and the consent settings match (`mode`, `consultation_code`).
- [ ] Tested with real (synthetic-content) consents on the target FHIR server: opposition denies, oscuramento hides without a trace, and research-only opposition leaves treatment access alone.

## Data protection

- [ ] **(external)** DPIA completed with the DPO, using [the template](compliance/dpia-template.md). Residual risks accepted by the controller.
- [ ] **(external)** Record of processing (Art. 30) updated, using [the template](compliance/records-of-processing.md).
- [ ] **(external)** Data processing agreement (Art. 28) signed with whoever hosts or operates Scintilla, if not the controller itself.
- [ ] Audit retention period set and documented, and backups covered.
- [ ] Patient information notice updated to mention AI-assisted access through Scintilla, where the controller decides it's needed.

## Clinical and regulatory

- [ ] **(external)** Every quality measure intended for production reviewed by at least two clinicians following [docs/quality-measures.md](quality-measures.md), with the harness passing and the registry entry set to `validated`. Production loads only `validated` measures, so drafts can't run there.
- [ ] Intended-purpose statement unchanged: no diagnosis or treatment recommendations, so the system stays outside medical-device scope. **(external)** Regulatory review if any feature changes that.

## Operations

- [ ] **(external)** Load test against a staging copy of the target FHIR server at the expected peak, using `scripts/loadtest.py`. Rate limits and HPA thresholds tuned from the results.
- [ ] `/readyz` monitoring and alerts on `audit_unavailable`, `limiter_unavailable` and denial spikes.
- [ ] Scheduled `audit.verify`, with alerting on a non-zero exit.
- [ ] AuditEvent export flowing into the SIEM.
- [ ] Runbooks tested for key rotation, restore from backup and incident response ([deployment guide](deployment.md) §7–8).
