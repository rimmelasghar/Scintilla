# Deployment guide

This guide is for hospital, regional and vendor IT teams deploying Scintilla on-premise or in an EU cloud tenancy. It assumes Kubernetes 1.27+ and Helm 3. For a single Linux server without Kubernetes, see [self-hosting.md](self-hosting.md).

> Scintilla processes special-category health data (GDPR Art. 9). Complete the [go-live checklist](go-live-checklist.md) and the [DPIA template](compliance/dpia-template.md) before connecting a production FHIR server.

## Try it locally first

Before a real cluster, you can run the chart on **Docker Desktop's Kubernetes** (or kind) against the synthetic dev stack in about 5 minutes. This was tested on Kubernetes 1.36 with Helm 4.3. It runs in `dev` mode, with synthetic data only.

```bash
# 1. Dev FHIR server with synthetic patients, and the image (on the host)
docker compose -f deploy/docker/compose.dev.yml up -d --build

# 2. Throwaway PostgreSQL, Redis and the Secret the chart expects
kubectl create namespace scintilla-test
kubectl apply -f deploy/helm/examples/local/dependencies.yaml
kubectl -n scintilla-test rollout status deploy/postgres

# 3. Install the chart (the migration hook runs first)
helm upgrade --install scintilla deploy/helm/scintilla -n scintilla-test   -f deploy/helm/examples/local/values-local.yaml --wait

# 4. Call it
kubectl -n scintilla-test port-forward svc/scintilla-scintilla 8100:8000
curl -H "Host: 127.0.0.1:8000" http://127.0.0.1:8100/readyz      # {"status":"ready"}
```

Connect an MCP client to `http://127.0.0.1:8100/mcp` with header `Authorization: Bearer k8s-test-only-static-token`. The client must send `Host: 127.0.0.1:8000`, the public URL in the local values. Then try the scenarios in the README.

What this proves, and what it doesn't:
- **Proves:** the migration hook and its grants, readiness, rolling upgrades, pod hardening (non-root, read-only filesystem, no capabilities, no API token) and the audit chain across replicas.
- **Doesn't prove:** NetworkPolicy enforcement (Docker Desktop's network plugin doesn't enforce it; use Calico or Cilium to test it), production auth, TLS, or autoscaling under load.

Clean up with `helm uninstall scintilla -n scintilla-test && kubectl delete namespace scintilla-test`.

## 1. What you need

| Component | Requirement |
|---|---|
| Kubernetes | 1.27 or later, with NetworkPolicy enforced by the CNI |
| PostgreSQL | 16 or later, for the audit trail. Use a managed service or an HA cluster, with backups and point-in-time recovery. |
| Redis | 7 or later, for shared rate-limit counters only. TLS (`rediss://`) and a password are recommended. |
| Identity provider | OIDC/OAuth 2.1 (Keycloak, Entra ID, regional SSO) that issues JWTs with audience = Scintilla's public URL |
| FHIR R4 server | HTTPS. Supports client credentials or SMART Backend Services for Scintilla's own access. |
| CQL engine | Optional, for quality measures. HAPI FHIR clinical reasoning or compatible (`$evaluate-measure`). |
| Ingress | TLS 1.2+ termination (TLS 1.3 preferred) that forwards the public `Host` |
| Secret manager | Vault, a cloud KMS-backed secret store, or sealed secrets synced into a Kubernetes Secret |

**Topologies**
- **On-premise:** in the hospital or regional datacentre, next to the FHIR server, with no inbound internet path.
- **EU cloud:** in the customer's own tenancy in an EU region. For Italian public administration, check that the provider holds the required ACN cloud qualification.

Scintilla calls no service it doesn't operate itself, and it hosts and calls no LLM. The MCP client decides which model sees the data.

## 2. Get the image

**Use the published image** (recommended). Each release publishes `ghcr.io/rimmelasghar/scintilla:<version>`. The image is scanned (no fixable HIGH or CRITICAL findings), carries a CycloneDX SBOM attestation, and is signed with keyless cosign. Verify it before use:

```bash
cosign verify ghcr.io/rimmelasghar/scintilla:0.1.1   --certificate-identity-regexp '^https://github.com/rimmelasghar/Scintilla/'   --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

Mirror it into your own registry if your cluster can't reach ghcr.io. The Helm chart is published too: `helm install scintilla oci://ghcr.io/rimmelasghar/charts/scintilla --version 0.1.1`.

**Or build it yourself:**

```bash
docker build -f deploy/docker/Dockerfile -t registry.example.invalid/scintilla:0.1.1 .
docker push registry.example.invalid/scintilla:0.1.1
```

Either way, deploy by digest (`image.digest`) and scan the image in your pipeline. The image runs as UID 10001, needs no writable root filesystem and has no shell entrypoint.

## 3. Prepare the database

Create two roles: the **schema owner**, used only by migrations, and the **app role**, used at runtime.

```sql
CREATE ROLE scintilla_owner LOGIN PASSWORD '<from your secret manager>';
CREATE DATABASE scintilla OWNER scintilla_owner;
CREATE ROLE scintilla_app LOGIN PASSWORD '<from your secret manager>' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE ALL ON DATABASE scintilla FROM PUBLIC;
GRANT CONNECT ON DATABASE scintilla TO scintilla_app;
```

Migrations create the `audit` schema and grant the app role `SELECT, INSERT` only. Triggers reject `UPDATE`, `DELETE` and `TRUNCATE` for every role (ADR-0004, ADR-0007). The Helm chart runs them automatically before each install or upgrade.

## 4. Register Scintilla with your identity providers

**MCP clients → Scintilla (resource server):**
- Issue tokens whose audience is `SCINTILLA_PUBLIC_URL` and that carry scope `scintilla.read` (plus `scintilla.aggregate` for quality measures).
- Include claims for roles, `purpose_of_use` and `fhir_practitioner`. See the README, "Access tokens".
- Keep tokens short-lived (15 minutes or less).

**Scintilla → FHIR (its own credentials):**
- **SMART Backend Services (recommended).** Generate a key pair (RSA 2048+ for RS384, or P-384 for ES384) inside your secret manager. Put the PEM in the Secret, then run `python -m scintilla.fhir.jwks` and register the printed public JWKS with the FHIR authorization server.
- **Client credentials.** Register a confidential client and put its secret in the Secret.
- In both cases, grant read-only system scopes (for example `system/*.rs`).

## 5. Create the Secret

The chart never contains secrets. Create the Secret it references (`existingSecret`) from your secret manager. Keys:

| Key | Purpose |
|---|---|
| `SCINTILLA_DEID__HMAC_KEY` | At least 32 random characters. Treat it as a long-lived key: rotate it by bumping `deid.keyVersion`. |
| `SCINTILLA_DB__URL` | `postgresql://scintilla_app:…@host:5432/scintilla?sslmode=verify-full` |
| `SCINTILLA_DB__MIGRATION_URL` | The same database, as `scintilla_owner` |
| `SCINTILLA_REDIS__URL` | `rediss://:…@host:6380/0` |
| `SCINTILLA_FHIR__PRIVATE_KEY` *or* `SCINTILLA_FHIR__CLIENT_SECRET` | The FHIR service credential for your auth mode |

## 6. Install with Helm

```bash
helm upgrade --install scintilla deploy/helm/scintilla \
  --namespace scintilla --create-namespace \
  -f my-values.yaml
```

In `my-values.yaml`, set:
- `config.publicUrl`
- `config.auth.*`, `config.fhir.*` and `config.consent.*`
- `image.digest`
- `ingress.*` (TLS is mandatory)
- `networkPolicy.egress`: the real CIDRs and ports of your FHIR server, IdP/JWKS, token endpoint, PostgreSQL and Redis

The chart enforces:
- non-root, read-only root filesystem, all capabilities dropped, `RuntimeDefault` seccomp
- no Kubernetes API token mounted
- a default-deny NetworkPolicy: ingress from the ingress controller only, egress only to cluster DNS and the CIDRs you list
- liveness on `/healthz` and readiness on `/readyz`
- at least two replicas, with a PodDisruptionBudget and HPA

**Before going live:** Scintilla refuses to start in `prod` when any of the following is true:
- auth is incomplete
- dev flags are set
- a URL isn't `https`
- a credential is missing
- the HMAC key is weak

Read the pod logs if a pod doesn't become ready. Setting names are logged, never their values.

## 7. Operate

| Task | How |
|---|---|
| Verify the audit chain | `kubectl exec deploy/scintilla-scintilla -- python -m scintilla.audit.verify` on a schedule (for example a CronJob). It exits 1 and reports the first bad sequence if it finds tampering. |
| Export to SIEM | `python -m scintilla.audit.export` streams FHIR `AuditEvent` NDJSON |
| Monitor | `/readyz` lists failing dependencies by name. Alert on denials by reason code, `audit_unavailable` and `limiter_unavailable`. |
| Rotate the FHIR key | Add a new key with a new `kid`, register the new JWKS, switch `fhir.keyId` and the Secret, then retire the old key |
| Rotate the HMAC key | Bump `deid.keyVersion` together with the new key. Earlier pseudonyms stay distinguishable by their prefix. |
| Upgrade | `helm upgrade` runs the migrations first. Audit migrations never drop data, and there is no automated downgrade. |
| Back up | PostgreSQL PITR backups of the `audit` schema, kept for the retention your DPO sets. Redis needs no backup. |

## 8. Incident response

- **Suspected token leak:** revoke the token at the IdP. Tokens are short-lived, and Scintilla stores none.
- **Suspected audit tampering:** run `audit.verify`, preserve the database snapshot, and compare with the SIEM copy of the exported AuditEvents.
- **Data protection breach:** follow GDPR Art. 33–34 (notify the Garante within 72 hours where required). The audit trail gives who, what, when, why and the patient pseudonym for every access.
