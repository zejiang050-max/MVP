from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class ProbeResult:
    name: str
    ok: bool
    status: int
    detail: str


Opener = Callable[[Request, float], Any]


def build_headers(token: str = "") -> dict[str, str]:
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def probe_api(base_url: str, token: str = "", opener: Opener | None = None, timeout: float = 10.0) -> list[ProbeResult]:
    opener = opener or _default_open
    clean_base_url = base_url.rstrip("/")
    results = [
        _probe_json(opener, f"{clean_base_url}/health", "health", token, timeout),
        _probe_templates(opener, f"{clean_base_url}/templates", token, timeout),
    ]
    if token:
        unauthorized = _probe_json(opener, f"{clean_base_url}/health", "token_auth", "", timeout)
        results.append(
            ProbeResult(
                name="token_auth",
                ok=unauthorized.status in {401, 403},
                status=unauthorized.status,
                detail="unauthorized request was rejected" if unauthorized.status in {401, 403} else unauthorized.detail,
            )
        )
    return results


def _probe_templates(opener: Opener, url: str, token: str, timeout: float) -> ProbeResult:
    result = _probe_json(opener, url, "templates", token, timeout)
    if not result.ok:
        return result
    try:
        payload = json.loads(result.detail)
    except json.JSONDecodeError:
        return ProbeResult("templates", False, result.status, "invalid json")
    templates = payload.get("templates", []) if isinstance(payload, dict) else []
    return ProbeResult("templates", bool(templates), result.status, f"{len(templates)} templates")


def _probe_json(opener: Opener, url: str, name: str, token: str, timeout: float) -> ProbeResult:
    request = Request(url, headers=build_headers(token), method="GET")
    try:
        with opener(request, timeout) as response:
            status = int(getattr(response, "status", 200))
            body = response.read().decode("utf-8")
    except HTTPError as exc:
        try:
            exc.close()
        except Exception:
            pass
        return ProbeResult(name, False, int(exc.code), str(exc))
    except URLError as exc:
        return ProbeResult(name, False, 0, str(exc.reason))
    except OSError as exc:
        return ProbeResult(name, False, 0, str(exc))
    return ProbeResult(name, 200 <= status < 300, status, body)


def _default_open(request: Request, timeout: float) -> Any:
    return urlopen(request, timeout=timeout)


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe DocNode Assistant FastAPI endpoints.")
    parser.add_argument("--base-url", default=os.getenv("API_BASE_URL", "http://localhost:8000"))
    parser.add_argument("--token", default=os.getenv("API_TOKEN", ""))
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()

    results = probe_api(args.base_url, args.token, timeout=args.timeout)
    for result in results:
        status = "OK" if result.ok else "FAIL"
        print(f"[{status}] {result.name} status={result.status} {result.detail}")
    return 0 if all(result.ok for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
