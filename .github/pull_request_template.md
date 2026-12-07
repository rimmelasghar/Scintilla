## What and why

<!-- What does this change, and why is it needed? Link the issue. -->

## Security impact

<!-- Does this touch authentication, policy, audit, de-identification/consent, outbound calls or deployment security? Answer yes/no for each that applies, and explain. -->

- Auth / policy:
- Audit:
- De-identification / consent:
- Outbound calls:
- Deployment security:

## Tests

<!-- Tests added or changed. Paste the result of the checks you ran; say honestly if something failed or wasn't run. -->

- [ ] `ruff check` and `ruff format --check`
- [ ] `mypy src` (strict)
- [ ] `pytest tests/unit tests/security`
- [ ] `pytest tests/integration` (dev stack), if relevant

## Checklist

- [ ] Synthetic data only: no real patient data, no realistic identifiers, no secrets
- [ ] No security test weakened, skipped or deleted
- [ ] Docs updated (`docs/`, ADR if architecture or security changed, `.env.example` for new settings)
- [ ] Conventional Commit messages
