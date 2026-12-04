# Data Protection Impact Assessment: Scintilla deployment

*Template. Engineering input to the controller's DPIA under GDPR Art. 35 and the Garante's guidance on health data and the FSE. This is not legal advice: the controller's DPO completes, adapts and approves it. Sections marked ✎ are for the controller.*

| | |
|---|---|
| Controller ✎ | [Health authority / hospital / region] |
| DPO ✎ | [Name, contact] |
| Processor(s) ✎ | [Hosting or operating party, if not the controller] |
| Scintilla version | [e.g. 0.1.0, image digest] |
| Date / review cycle ✎ | [date] / [annual, or on any significant change] |

## 1. Why a DPIA is required

The processing involves special-category data (Art. 9, health) at scale, new technology (AI assistants acting through MCP), and systematic access to clinical records. Each meets the Art. 35(3) and EDPB criteria that require a DPIA.

## 2. Description of the processing

**Purpose.** Let authorised staff use AI assistants to read clinical data from the FHIR server under governance. The permitted purposes are treatment (`TREAT`), quality improvement (`QUALITY`) and research (`RESEARCH`), each limited to the roles allowed to act under it. Scintilla makes no diagnostic or treatment decisions.

**Data subjects.** ✎ Patients whose records are in [FHIR server / FSE]; staff who use the system (identifiers in the audit trail).

**Data categories.**

| Purpose | What leaves Scintilla towards the AI client |
|---|---|
| Treatment (clinician) | Patient FHIR id; coded conditions, labs, medications, encounters and allergies with dates; gender and birth date |
| Research | The same clinical codes, with keyed pseudonyms in place of ids and year-month dates (birth year only) |
| Quality | Aggregate counts and scores only; counts between 1 and k−1 suppressed (k = ✎, default 10) |

**Never returned:** names, addresses, contacts, codice fiscale, free-text notes and narrative, documents.

**Recipients.** ✎ The AI client and the LLM provider the controller's client uses. Scintilla itself sends data to no third party. **The choice of LLM and where it runs is the controller's, and is the largest residual risk: assess it separately (§6, R1).**

**Retention.** Scintilla keeps no clinical data. Audit records (who, what, why, decision, pseudonymised patient, timings): ✎ [period].

**Data flow.** IdP issues a token → MCP client → Scintilla (authorization, audit, minimisation) → FHIR server / CQL engine, using Scintilla's own service credentials → minimised result → MCP client → LLM ✎.

## 3. Necessity and proportionality

| Principle | How the deployment meets it |
|---|---|
| Lawful basis ✎ | Art. 9(2)(h) for care; (i)/(j) for quality and research, with national law ✎ |
| Purpose limitation | Purpose of use is required on every call, limited to the purposes the token grants, and audited |
| Minimisation | Field allowlists per tool; no free text; pseudonymisation and date generalisation below identified level; small-cell suppression |
| Accuracy | Data is read live from the source of truth; codes are validated and labels come from controlled tables |
| Storage limitation | No clinical data stored; audit retention per ✎ |
| Integrity and confidentiality | See §5 |
| Data subject rights | FSE choices respected: opposition by purpose, oscuramento, explicit consultation consent (opt-in mode) |

## 4. Consultation ✎

Record the views of the DPO, the CISO, clinical leads and, where appropriate, patient representatives.

## 5. Technical and organisational measures (provided by Scintilla)

- **Authentication:** JWT validation (signature, issuer, audience, expiry, scopes, asymmetric algorithms only). No token passthrough.
- **Authorization:** deny by default, then role, purpose, care relationship (`CareTeam`) and consent. Errors deny.
- **Patient choices:** opposition, oscuramento without a trace, and opt-in consultation consent (ADR-0010).
- **Audit:** an append-only, hash-chained record of every call, allowed or denied. If an audit write fails, the call is denied. Records export as FHIR `AuditEvent`, and a verifier detects tampering.
- **Prompt-injection resistance:** FHIR free text is never returned; output is structured and typed.
- **Abuse limits:** exact-match patient lookup only, per-user rate limits, page and result caps.
- **Infrastructure:** non-root, read-only container; default-deny network policy; TLS; Host/Origin validation; secrets in a secret manager; logs redacted.
- **Engineering assurance:** security test suite in CI, dependency audit, secret scanning.

## 6. Risks and residual risk ✎

| # | Risk | Likelihood / severity ✎ | Measures | Residual ✎ |
|---|---|---|---|---|
| R1 | Clinical data reaches an LLM outside the controller's control | | Minimisation and pseudonymisation; the **controller must choose an EU-hosted or contractually bound model** | |
| R2 | Over-broad access by a legitimate user | | Purpose, role and care-relationship checks; audit review | |
| R3 | Enumeration of patients by an agent | | Exact-match lookup only, care relationship, rate limits, audit alerts | |
| R4 | Prompt injection through clinical text | | No free text returned; read-only tools | |
| R5 | Compromised client token | | Short-lived tokens, audience binding, revocation at the IdP | |
| R6 | Audit tampering by an insider | | INSERT-only grants, triggers, hash chain, SIEM export | |
| R7 | Re-identification from pseudonymised or aggregate output | | Keyed pseudonyms, date generalisation, small-cell suppression | |
| R8 | Patient opposition or oscuramento not honoured | | FSE consent evaluation; consent data must be complete in the FHIR server ✎ | |
| R9 | Service unavailable | | Readiness checks, HPA, PDB; fail-closed design means no unaudited access | |

## 7. Sign-off ✎

| Role | Name | Decision | Date |
|---|---|---|---|
| DPO | | | |
| Controller | | | |
| CISO | | | |
