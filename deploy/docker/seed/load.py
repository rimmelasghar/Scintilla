"""Load synthetic seed data into the DEV FHIR server only.

    python load.py http://hapi:8080/fhir /seed

Posts every transaction Bundle in <dir>/data/*.json and PUTs the resources in
<dir>/measures/*.json. Refuses any base URL that isn't the local compose stack
(AGENTS.md rule 2). Standard library only. This is a dev tool, not part of the
Scintilla server, which stays read-only.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

DEV_HOSTS = {"hapi", "localhost", "127.0.0.1"}
HEADERS = {"Content-Type": "application/fhir+json", "Accept": "application/fhir+json"}


def _request(method: str, url: str, body: object | None = None, timeout: float = 30) -> int:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=HEADERS)  # noqa: S310
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - dev host checked
        return int(resp.status)


def wait_for(base: str, attempts: int = 90) -> None:
    for _ in range(attempts):
        try:
            if _request("GET", f"{base}/metadata", timeout=5) == 200:
                return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(2)
    raise SystemExit("FHIR server did not become ready")


def main(base: str, root: Path) -> int:
    host = urlsplit(base).hostname or ""
    if urlsplit(base).scheme != "http" or host not in DEV_HOSTS:
        raise SystemExit(f"refusing to seed non-dev FHIR host: {host!r}")
    wait_for(base)
    for path in sorted((root / "data").glob("*.json")):
        bundle = json.loads(path.read_text(encoding="utf-8"))
        status = _request("POST", base, bundle, timeout=120)
        print(f"loaded {path.name}: HTTP {status}")
    for path in sorted((root / "measures").glob("*.json")):
        resource = json.loads(path.read_text(encoding="utf-8"))
        url = f"{base}/{resource['resourceType']}/{resource['id']}"
        status = _request("PUT", url, resource)
        print(f"loaded {path.name}: HTTP {status}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
