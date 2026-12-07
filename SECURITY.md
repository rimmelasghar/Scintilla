# Security policy

Scintilla mediates access to health data, so we treat security reports as a priority.

## Reporting a vulnerability

**Don't open a public issue, discussion or pull request for a security problem.**

Report it privately through GitHub's **"Report a vulnerability"** button on the repository's *Security* tab (private vulnerability reporting). If that option isn't available to you, open a minimal public issue asking a maintainer to contact you privately, **without any details** of the vulnerability.

Please include:
- the affected version or commit
- what an attacker could do, and under which conditions
- steps to reproduce, using **synthetic data only**; never send real patient data, tokens or credentials
- any suggested fix

## What to expect

- Acknowledgement within 5 working days.
- An assessment and a planned fix timeline within 15 working days.
- Credit in the release notes if you want it.
- Coordinated disclosure: please give us a reasonable time to release a fix before publishing details.

## Scope

In scope: the code in this repository, including the Docker and Helm deployment files. Examples:
- bypassing authentication or the policy engine
- reading data a caller shouldn't see (cross-patient access, oscuramento or consent bypass, free-text leakage)
- tampering with or evading the audit trail
- SSRF or token leakage through outbound calls
- prompt injection that makes a tool return data it shouldn't

Out of scope: vulnerabilities in a specific deployment's infrastructure (report those to the operator), and findings that need a compromised host or administrator access.

## Supported versions

Scintilla is pre-1.0. Security fixes are made on `main` and in the latest release only.

## For deployers

Each organisation running Scintilla with real data is the data controller and is responsible for its own security assessment, penetration testing and incident response. See [docs/go-live-checklist.md](docs/go-live-checklist.md) and [docs/deployment.md](docs/deployment.md).
