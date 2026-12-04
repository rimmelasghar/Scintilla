# Record of processing activities (Art. 30): Scintilla entry

*Template entry for the controller's Art. 30 register. Fields marked ✎ are for the controller. This is not legal advice.*

| Field | Entry |
|---|---|
| Name of the processing | AI-assisted governed access to clinical records through Scintilla (MCP gateway) |
| Controller and contact ✎ | |
| DPO contact ✎ | |
| Joint controller / processor ✎ | [hosting or operating party, under an Art. 28 agreement] |
| Purposes | Treatment support (`TREAT`); quality improvement (`QUALITY`); research (`RESEARCH`), within the legal bases below |
| Legal basis ✎ | Art. 6(1)(c)/(e) and Art. 9(2)(h); for quality and research, 9(2)(i)/(j) with national law |
| Categories of data subjects | Patients in the connected FHIR server / FSE; staff users (audit only) |
| Categories of personal data | Health data (conditions, lab results, medications, encounters, allergies), gender, birth date, FHIR ids or keyed pseudonyms; staff identifiers in the audit trail |
| Data not processed | Names, addresses, contacts, free-text clinical notes, documents, codice fiscale (used only for exact lookup, never returned, pseudonymised in audit) |
| Recipients ✎ | Authorised staff through their AI client; [the LLM provider chosen by the controller] |
| Transfers outside the EU ✎ | None by Scintilla. [State the LLM provider's location and safeguards.] |
| Retention ✎ | No clinical data stored by Scintilla. Audit records: [period]. |
| Security measures (Art. 32) | Token validation; deny-by-default authorization; consent and oscuramento enforcement; minimisation and pseudonymisation; append-only hash-chained audit; TLS; non-root, read-only containers; network isolation; secrets in a secret manager; log redaction. See the DPIA §5. |
| DPIA reference ✎ | [link to the completed DPIA] |
