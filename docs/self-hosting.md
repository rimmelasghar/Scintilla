# Self-hosting Scintilla

This guide is for IT teams at hospitals, health authorities and software vendors who run Scintilla on their own infrastructure. It covers a production installation on a single Linux host with Docker Compose, from an empty server to a verified, monitored service.

**Which guide do I need?**

| You run | Use |
|---|---|
| One or two Linux servers, no Kubernetes | **This guide** |
| Kubernetes | [deployment.md](deployment.md) and the Helm chart in `deploy/helm/scintilla` |
| A laptop, for evaluation with synthetic data | [README quickstart](../README.md#quickstart) |

> Scintilla processes special-category health data (GDPR Art. 9). Installing it is the easy part. Before you connect a production FHIR server, work through the [go-live checklist](go-live-checklist.md). Scintilla itself refuses to start in production until its regional profile is confirmed (ADR-0012), and it runs only clinically validated quality measures (ADR-0013).

---

## 1. What you are installing

```
MCP clients ──HTTPS──▶ reverse proxy (TLS) ──▶ Scintilla :8000 (localhost only)
                                                  │
                    ┌─────────────────────────────┼──────────────────────────┐
                    ▼                             ▼                          ▼
          PostgreSQL (audit trail)        Redis (rate limits)      FHIR server · CQL engine
          bundled or external             bundled                  yours, over HTTPS
```

`deploy/docker/compose.prod.yml` runs these containers:

| Container | Purpose | Notes |
|---|---|---|
| `scintilla` | The MCP server | Binds to `127.0.0.1:8000` only; read-only filesystem, all capabilities dropped, non-root |
| `migrate` | Applies the audit schema, then exits | Runs on every start; it never drops data |
| `postgres` | Audit trail | Optional; replace with your managed or HA PostgreSQL |
| `redis` | Shared rate-limit counters | No persistence, password required, non-root |

Scintilla stores no clinical data, calls no external service other than the ones you configure, and hosts no LLM.

## 2. Requirements

**Host**

| | Minimum | Recommended for production |
|---|---|---|
| OS | Linux x86_64 with Docker Engine 24+ and Compose v2 | Same, current LTS distribution, auto-applied security updates |
| CPU / RAM | 2 vCPU / 4 GB | 4 vCPU / 8 GB |
| Disk | 20 GB | 50 GB+ SSD; the audit trail grows with usage (roughly 2 KB per tool call: two records plus indexes) |
| Network | Outbound HTTPS to the FHIR server and IdP; inbound 443 from MCP clients | Behind your firewall; no inbound internet path unless clients require it |

**Services you provide**

| | Requirement |
|---|---|
| Identity provider | OIDC/OAuth 2.1 (Keycloak, Entra ID, regional SSO) that issues JWTs with audience = Scintilla's public URL |
| FHIR R4 server | HTTPS; supports OAuth client credentials or SMART Backend Services for Scintilla's own access |
| CQL engine | Optional, for quality measures: HAPI FHIR clinical reasoning (v8.12+) or compatible |
| TLS certificate | For the public hostname, from your CA or ACME |
| Secret storage | Somewhere to keep the generated secrets: a vault, or root-only files on this host at minimum |

## 3. Prepare the host

Run as root or with sudo.

```bash
# Dedicated, root-owned config directory: secrets never live in the Git checkout
install -d -m 700 /etc/scintilla

# Get the code at a released tag. Until the first release is tagged, use main
# and record the exact commit you deployed (git rev-parse HEAD).
git clone https://github.com/rimmelasghar/Scintilla.git /opt/scintilla
cd /opt/scintilla && git checkout v0.1.0

# Use the published, signed image (verify it, see deployment.md §2) ...
docker pull ghcr.io/rimmelasghar/scintilla:0.1.1
# ... or build it yourself
docker build -f deploy/docker/Dockerfile -t scintilla:0.1.1 .
```

Harden the host as you would any server holding health data: SSH keys only, a firewall allowing only 443 inbound (and SSH from your admin network), automatic security updates, and time sync (NTP). Token validation depends on an accurate clock.

## 4. Register Scintilla with your identity providers

You need two registrations. They can be on the same IdP.

**a) Scintilla as an API (MCP clients → Scintilla)**
- Create a resource server or API with identifier = your public URL, for example `https://scintilla.example-asl.it/mcp`. That value is the token audience.
- Define scopes `scintilla.read` and `scintilla.aggregate`.
- Have tokens carry these claims: `roles` (mapped to clinician / quality_analyst / researcher), `purpose_of_use` (`TREAT`, `QUALITY`, `RESEARCH`), and for clinicians `fhir_practitioner` (their FHIR Practitioner id).
- Keep access tokens short-lived (15 minutes or less).

**b) Scintilla as a client (Scintilla → FHIR)**
- Preferred: **SMART Backend Services.** Generate a key pair (RSA 3072 for RS384, or P-384 for ES384). Keep the private key in your secret storage. After §5, run `python -m scintilla.fhir.jwks` and register the printed public JWKS.
- Alternative: a confidential client with a client secret.
- Grant read-only system scopes, for example `system/*.rs`.

## 5. Configure

Create three files in `/etc/scintilla`, all mode 600 and owned by root.

**`/etc/scintilla/compose.env`**: values the compose file needs. Generate the passwords:

```bash
gen() { python3 -c "import secrets; print(secrets.token_urlsafe(32))"; }
cat > /etc/scintilla/compose.env <<EOF
SCINTILLA_IMAGE=scintilla:0.1.0
SCINTILLA_OWNER_DB_PASSWORD=$(gen)
SCINTILLA_APP_DB_PASSWORD=$(gen)
SCINTILLA_REDIS_PASSWORD=$(gen)
EOF
chmod 600 /etc/scintilla/compose.env
```

**`/etc/scintilla/scintilla.env`**: the server's settings. Start from this template, and see [`.env.example`](../.env.example) for every option.

```bash
SCINTILLA_ENV=prod
SCINTILLA_PUBLIC_URL=https://scintilla.example-asl.it/mcp
SCINTILLA_HOST=0.0.0.0

# MCP client tokens (your IdP)
SCINTILLA_AUTH__ISSUER=https://idp.example-asl.it/realms/health
SCINTILLA_AUTH__JWKS_URI=https://idp.example-asl.it/realms/health/protocol/openid-connect/certs
SCINTILLA_AUTH__ALGORITHM=RS256
SCINTILLA_AUTH__ROLE_MAPPING={"medico":"clinician","qualita":"quality_analyst"}

# FHIR server and Scintilla's own credentials (SMART Backend Services)
SCINTILLA_FHIR__BASE_URL=https://fhir.example-asl.it/fhir
SCINTILLA_FHIR__AUTH_MODE=private_key_jwt
SCINTILLA_FHIR__TOKEN_URL=https://idp.example-asl.it/realms/health/protocol/openid-connect/token
SCINTILLA_FHIR__CLIENT_ID=scintilla
SCINTILLA_FHIR__KEY_ID=scintilla-2026-1
SCINTILLA_FHIR__SIGNING_ALGORITHM=RS384
SCINTILLA_FHIR__SCOPE=system/*.rs
SCINTILLA_FHIR__PRIVATE_KEY="-----BEGIN PRIVATE KEY-----
...your key...
-----END PRIVATE KEY-----"

# Regional profile (§6)
SCINTILLA_PROFILE__PATH=/etc/scintilla/profile.json

# Secrets: copy the passwords from compose.env
SCINTILLA_DEID__HMAC_KEY=<at least 32 random characters: run gen again>
SCINTILLA_DB__URL=postgresql://scintilla_app:<APP_DB_PASSWORD>@postgres:5432/scintilla
SCINTILLA_DB__MIGRATION_URL=postgresql://scintilla_owner:<OWNER_DB_PASSWORD>@postgres:5432/scintilla
SCINTILLA_REDIS__URL=redis://:<REDIS_PASSWORD>@redis:6379/0
```

Notes:
- **The HMAC key** derives patient pseudonyms. Store a copy in your secret storage. Losing it means future pseudonyms no longer match past ones.
- **External PostgreSQL:** point the two DB URLs at your server (with `?sslmode=verify-full`), create the roles as in [deployment.md §3](deployment.md#3-prepare-the-database), and remove the `postgres` service from the compose file.
- **Client secret instead of SMART:** set `SCINTILLA_FHIR__AUTH_MODE=client_credentials` and `SCINTILLA_FHIR__CLIENT_SECRET`, and drop the key settings.

**`/etc/scintilla/profile.json`**: see §6.

## 6. Confirm the regional profile

Scintilla needs to know which identifier and coding-system URIs your FHIR server uses (ADR-0012). Outside dev, it won't start until every entry is confirmed.

1. Copy the national base as a starting point:
   ```bash
   cp /opt/scintilla/src/scintilla/profiles/hl7-italia-base.json /etc/scintilla/profile.json
   ```
2. Run the conformance probe against your **test** FHIR server. Use a copy of `scintilla.env` with `SCINTILLA_ENV=dev` and the test server's URL:
   ```bash
   docker run --rm --env-file /etc/scintilla/scintilla-test.env \
     -v /etc/scintilla/profile.json:/etc/scintilla/profile.json:ro \
     scintilla:0.1.0 python -m scintilla.profiles.probe --sample 200
   ```
   The report lists the identifier and code-system URIs the server actually uses (counts only, never values), and the shapes of its Consent resources.
3. With your regional FSE team, compare the report with the profile. Set each confirmed entry to `"status": "confirmed"`, add any national URIs the server uses, remove entries you don't use (for example AIC), and fill in `"confirmed_by"`. Also confirm the Consent settings (`SCINTILLA_CONSENT__*`, ADR-0010).

## 7. Put TLS in front

Scintilla listens on `127.0.0.1:8000` only. Terminate TLS in a reverse proxy on the same host. An nginx example:

```nginx
server {
    listen 443 ssl http2;
    server_name scintilla.example-asl.it;

    ssl_certificate     /etc/ssl/scintilla/fullchain.pem;
    ssl_certificate_key /etc/ssl/scintilla/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    add_header Strict-Transport-Security "max-age=31536000" always;

    client_max_body_size 1m;

    location /mcp {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;          # must match SCINTILLA_PUBLIC_URL's host
        proxy_http_version 1.1;
        proxy_buffering off;                  # Streamable HTTP responses
        proxy_read_timeout 300s;
    }

    location = /healthz { proxy_pass http://127.0.0.1:8000; }
    location = /readyz  { allow 10.0.0.0/8; deny all; proxy_pass http://127.0.0.1:8000; }
}

server { listen 80; server_name scintilla.example-asl.it; return 301 https://$host$request_uri; }
```

Scintilla checks the `Host` and `Origin` headers against DNS rebinding. Forward the public hostname unchanged; otherwise requests get `421`. For extra hostnames, set `SCINTILLA_ALLOWED_HOSTS`.

## 8. Start and verify

```bash
cd /opt/scintilla
docker compose -f deploy/docker/compose.prod.yml --env-file /etc/scintilla/compose.env up -d
docker compose -f deploy/docker/compose.prod.yml --env-file /etc/scintilla/compose.env ps
```

Expected: `postgres` and `redis` healthy, `migrate` exited (0), `scintilla` running.

**Checks**

```bash
curl -s https://scintilla.example-asl.it/healthz                 # {"status":"ok"}
curl -s http://127.0.0.1:8000/readyz                              # {"status":"ready"}
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://scintilla.example-asl.it/mcp   # 401: auth is enforced
```

If `scintilla` keeps restarting, read its log: `docker compose ... logs scintilla`. Startup refusals name the setting that failed, never its value (see §12).

**First real call.** Get a token from your IdP for a test clinician, then connect an MCP client (README, "Connecting an MCP client") to `https://scintilla.example-asl.it/mcp`. Use a test patient on the test FHIR server first.

## 9. Operate

**Audit trail**
```bash
# Verify the hash chain (schedule daily, alert on non-zero exit)
docker compose -f deploy/docker/compose.prod.yml --env-file /etc/scintilla/compose.env \
  exec scintilla python -m scintilla.audit.verify

# Export FHIR AuditEvents to your SIEM (NDJSON on stdout)
docker compose -f deploy/docker/compose.prod.yml --env-file /etc/scintilla/compose.env \
  exec -T scintilla python -m scintilla.audit.export > /var/log/scintilla/audit-$(date +%F).ndjson
```

Records can't be edited or deleted, not even by the database owner. Set retention with your DPO, and archive old partitions or dumps according to that policy.

**Backups.** Back up the PostgreSQL `audit` schema with point-in-time recovery if you can. For the bundled database, at minimum run a nightly `pg_dump` to encrypted off-host storage:
```bash
docker compose -f deploy/docker/compose.prod.yml --env-file /etc/scintilla/compose.env \
  exec -T postgres pg_dump -U scintilla_owner -n audit scintilla | gzip > audit-$(date +%F).sql.gz
```
Redis needs no backup. Also keep `/etc/scintilla` (encrypted), because it holds the HMAC key and the profile.

**Monitoring.** Watch:
- `/readyz`: it names failing components (`fhir`, `audit_db`, `redis`)
- container restarts
- denial spikes by reason code in the logs, especially `audit_unavailable` and `limiter_unavailable`, which mean the service is denying everything (by design, it fails closed)

Logs are redacted (no identifiers, tokens or codici fiscali), but treat them as confidential anyway.

**Updates**
```bash
cd /opt/scintilla && git fetch --tags && git checkout v0.2.0
docker build -f deploy/docker/Dockerfile -t scintilla:0.2.0 .
sed -i 's/^SCINTILLA_IMAGE=.*/SCINTILLA_IMAGE=scintilla:0.2.0/' /etc/scintilla/compose.env
docker compose -f deploy/docker/compose.prod.yml --env-file /etc/scintilla/compose.env up -d
```
Migrations run first and never drop data. Read the release notes for config changes. To roll back, switch `SCINTILLA_IMAGE` back to the previous tag.

**Key rotation**

| Key | How |
|---|---|
| FHIR signing key | Generate a new key with a new `kid`, register the new JWKS (`python -m scintilla.fhir.jwks`), then update `SCINTILLA_FHIR__PRIVATE_KEY` and `__KEY_ID` and restart. Retire the old key afterwards. |
| HMAC key | Rotate only with a plan: set a new key **and** bump `SCINTILLA_DEID__KEY_VERSION` (for example `v2`), so new pseudonyms are visibly different from old ones |
| DB and Redis passwords | Change them in the database or Redis and in both env files, then restart |

## 10. Hardening checklist

- [ ] Image built from a tagged release and scanned (for example `trivy image scintilla:0.1.0`). Better: build in CI, push to your registry and deploy by digest.
- [ ] `/etc/scintilla` is root-only (700) and its files 600. No secrets in the Git checkout, shell history or tickets.
- [ ] Only 443 open inbound. PostgreSQL and Redis aren't published on the host; that's the compose default.
- [ ] TLS 1.2+ with HSTS. `/readyz` not exposed publicly.
- [ ] `SCINTILLA_ENV=prod` and the server starts, which means every production check passed (auth, https, credentials, confirmed profile, strong HMAC key).
- [ ] Audit verify scheduled and the SIEM export flowing.
- [ ] Host patching, NTP and disk monitoring in place.
- [ ] [Go-live checklist](go-live-checklist.md) complete: pen test, DPIA, clinical validation, regional confirmation.

## 11. Connecting through a tunnel (testing only)

Tools such as ngrok are convenient for trying Scintilla with cloud-hosted MCP clients, but they bypass your network perimeter. Use them only with a **dev** instance and **synthetic data**, never with a production FHIR server. If you use one, forward with the host header rewritten (`ngrok http 8000 --host-header=rewrite`) and stop the tunnel when you're done.

## 12. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `scintilla` exits: `invalid setting …` | A setting is missing or invalid. The message names the setting, never its value. Compare with `.env.example`. |
| Exits: `refusing to start: profile … has unconfirmed entries` | Finish §6. Production needs every profile entry confirmed. |
| Exits: `unsafe configuration: … must use https` | Outside dev, every URL (public, JWKS, FHIR, token, CQL) must be https |
| `421 Misdirected Request` | The proxy isn't forwarding the public `Host`. Set `proxy_set_header Host $host;` or add the host to `SCINTILLA_ALLOWED_HOSTS`. |
| `401` on every call | Token problem: wrong audience (must equal `SCINTILLA_PUBLIC_URL` exactly), expired token, or missing `scintilla.read` scope. Check the clock. |
| Tool error `role_not_allowed` or `purpose_not_allowed` | The token's roles aren't mapped (`SCINTILLA_AUTH__ROLE_MAPPING`), or the purpose isn't in the token |
| `no_care_relationship` for every patient | Clinicians need `fhir_practitioner` in their token, and the FHIR server needs `CareTeam` data |
| `audit_unavailable` | PostgreSQL unreachable, or the app role is missing grants. Check `/readyz` and the `migrate` log. Scintilla denies all calls until it's fixed. |
| `limiter_unavailable` | Redis unreachable or a wrong password in `SCINTILLA_REDIS__URL` |
| `upstream_error` | The FHIR server or token endpoint failed. Check the service credentials and FHIR availability. |
| `measure_integrity` | The CQL Library on the engine doesn't match the registry hash. Re-deploy the approved Library version. |
| `readyz` reports `fhir` | FHIR server unreachable from the host, or the TLS certificate isn't trusted |

Every client-facing error includes a `correlation_id`. Search the logs and the audit export for it to find the matching record.

## 13. Uninstall

```bash
docker compose -f deploy/docker/compose.prod.yml --env-file /etc/scintilla/compose.env down
```

`down` keeps the `pgdata` volume. **Don't** add `-v` unless your DPO has confirmed the audit trail has been archived for its retention period: deleting it destroys evidence that regulations may require you to keep.
