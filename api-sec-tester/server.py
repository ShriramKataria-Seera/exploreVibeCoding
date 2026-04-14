#!/usr/bin/env python3
from __future__ import annotations

import base64
import json
import re
import shlex
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen


MAX_BODY_BYTES = 64 * 1024

SQL_ERROR_PATTERNS = [
    re.compile(r"SQLSTATE\[\w+\]", re.IGNORECASE),
    re.compile(r"\bSQL syntax\b", re.IGNORECASE),
    re.compile(r"\bYou have an error in your SQL\b", re.IGNORECASE),
    re.compile(r"\bmysql\b", re.IGNORECASE),
    re.compile(r"\bpostgres(?:ql)?\b", re.IGNORECASE),
    re.compile(r"\bORA-\d{4,}\b", re.IGNORECASE),
    re.compile(r"\bsqlite\b", re.IGNORECASE),
    re.compile(r"\bODBC\b", re.IGNORECASE),
]

STACK_TRACE_PATTERNS = [
    re.compile(r"Traceback \(most recent call last\)", re.IGNORECASE),
    re.compile(r"\bException in thread\b", re.IGNORECASE),
    re.compile(r"\bUnhandled exception\b", re.IGNORECASE),
    re.compile(r"\bNullPointerException\b", re.IGNORECASE),
    re.compile(r"\bSystem\.NullReferenceException\b", re.IGNORECASE),
    re.compile(r"\bStacktrace\b", re.IGNORECASE),
    re.compile(r"\bat [\w.$/]+\(.*:\d+\)", re.IGNORECASE),  # common Java stack frame
]

INTERESTING_HEADER_KEYS = [
    "content-type",
    "location",
    "set-cookie",
    "access-control-allow-origin",
    "access-control-allow-credentials",
    "access-control-allow-methods",
    "access-control-allow-headers",
    "vary",
    "strict-transport-security",
    "x-content-type-options",
    "x-frame-options",
    "content-security-policy",
    "referrer-policy",
    "permissions-policy",
    "cross-origin-resource-policy",
    "cross-origin-opener-policy",
    "cross-origin-embedder-policy",
]

# OWASP-style checklist taxonomy (human-readable buckets).
# Internal categories used by generated tests are mapped into these buckets so the
# UI/report can group findings in a checklist-friendly way.
CHECKLIST_CATEGORY_BY_INTERNAL: dict[str, str] = {
    "auth": "Authentication / Authorization",
    "methods": "HTTP Methods / Attack Surface",
    "cors": "CORS / Cross-Origin Controls",
    "injection": "Input Validation & Injection",
    "protocol": "Protocol / Content-Type Handling",
    "redirect": "Redirect Handling",
    "rate": "Rate Limiting / Resource Protection",
}

CHECKLIST_CATEGORY_BY_BASELINE_ID: dict[str, str] = {
    "baseline_unreachable": "Operational / Connectivity",
    "baseline_stack_trace": "Error Handling & Information Disclosure",
    "baseline_sql_error": "Error Handling & Information Disclosure",
    "info_hsts_missing": "Transport & Session Security",
    "cookie_httponly_missing": "Transport & Session Security",
    "cookie_secure_missing": "Transport & Session Security",
    "info_server_header": "Error Handling & Information Disclosure",
    "info_x_powered_by": "Error Handling & Information Disclosure",
    "cors_star_with_credentials": "CORS / Cross-Origin Controls",
    "cors_star": "CORS / Cross-Origin Controls",
    "x_content_type_options": "Security Headers / Hardening",
    "info_xcto_missing": "Security Headers / Hardening",
    "info_xfo_missing": "Security Headers / Hardening",
    "info_csp_missing": "Security Headers / Hardening",
    "info_referrer_policy_missing": "Security Headers / Hardening",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def json_response(handler: SimpleHTTPRequestHandler, status: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def read_json_body(handler: SimpleHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length", "0") or "0")
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    return json.loads(raw.decode("utf-8"))


def clamp_text(text: str, limit: int = 2000) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "…"

def checklist_category_for_test(test: dict[str, Any]) -> str:
    internal = str(test.get("category") or "").strip().lower()
    return CHECKLIST_CATEGORY_BY_INTERNAL.get(internal, internal or "Other")


def checklist_category_for_baseline_finding(finding: dict[str, Any]) -> str:
    fid = str(finding.get("id") or "").strip()
    if fid:
        return CHECKLIST_CATEGORY_BY_BASELINE_ID.get(fid, "Other")
    return "Other"


@dataclass
class RequestSpec:
    method: str
    url: str
    headers: dict[str, str]
    body: bytes | None

    def sanitized(self) -> dict[str, Any]:
        redacted_headers = {}
        for k, v in self.headers.items():
            lk = k.lower()
            if lk in ("authorization", "cookie", "x-api-key"):
                redacted_headers[k] = "REDACTED"
            else:
                redacted_headers[k] = v
        return {
            "method": self.method,
            "url": self.url,
            "headers": redacted_headers,
            "body_preview": clamp_text(self.body.decode("utf-8", errors="replace"), 4000) if self.body else "",
        }


@dataclass
class ResponseObs:
    ok: bool
    status: int | None
    duration_ms: int
    headers: dict[str, str]
    body_preview: str
    error: str | None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


def send_request(spec: RequestSpec, timeout_s: float, *, follow_redirects: bool = True) -> ResponseObs:
    start = time.perf_counter()
    try:
        data = spec.body
        if data and spec.method.upper() in ("GET", "HEAD"):
            data = None
        if urlsplit(spec.url).scheme not in ("http", "https"):
            dur = int((time.perf_counter() - start) * 1000)
            return ResponseObs(False, None, dur, {}, "", "Only http/https URLs are supported.")
        req = Request(
            spec.url,
            data=data,
            headers=spec.headers,
            method=spec.method.upper(),
        )
        if follow_redirects:
            opener = None
        else:
            opener = build_opener(_NoRedirect())

        if opener:
            resp_ctx = opener.open(req, timeout=timeout_s)
        else:
            resp_ctx = urlopen(req, timeout=timeout_s)

        with resp_ctx as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            headers = {k: v for k, v in resp.headers.items()}
            raw = resp.read(MAX_BODY_BYTES + 1)
            body_preview = raw[:MAX_BODY_BYTES].decode("utf-8", errors="replace")
            if len(raw) > MAX_BODY_BYTES:
                body_preview += "\n…(truncated)…"
            dur = int((time.perf_counter() - start) * 1000)
            return ResponseObs(True, int(status), dur, headers, body_preview, None)
    except HTTPError as e:
        raw = b""
        try:
            raw = e.read(MAX_BODY_BYTES + 1)
        except Exception:
            pass
        body_preview = raw[:MAX_BODY_BYTES].decode("utf-8", errors="replace")
        if len(raw) > MAX_BODY_BYTES:
            body_preview += "\n…(truncated)…"
        dur = int((time.perf_counter() - start) * 1000)
        return ResponseObs(False, int(e.code), dur, dict(getattr(e, "headers", {}) or {}), body_preview, str(e))
    except URLError as e:
        dur = int((time.perf_counter() - start) * 1000)
        return ResponseObs(False, None, dur, {}, "", f"URLError: {e}")
    except Exception as e:
        dur = int((time.perf_counter() - start) * 1000)
        return ResponseObs(False, None, dur, {}, "", f"{type(e).__name__}: {e}")


def parse_curl(curl_command: str) -> RequestSpec:
    tokens = shlex.split(curl_command.strip())
    if not tokens:
        raise ValueError("Empty curl command.")
    if tokens[0] == "curl":
        tokens = tokens[1:]

    method: str | None = None
    url: str | None = None
    headers: dict[str, str] = {}
    data_parts: list[str] = []

    i = 0
    while i < len(tokens):
        t = tokens[i]

        def next_token() -> str:
            nonlocal i
            if i + 1 >= len(tokens):
                raise ValueError(f"Missing value for {t}")
            i += 1
            return tokens[i]

        if t in ("-X", "--request"):
            method = next_token().upper()
        elif t in ("-H", "--header"):
            line = next_token()
            if ":" not in line:
                raise ValueError("Header must look like 'Name: value'.")
            name, value = line.split(":", 1)
            headers[name.strip()] = value.strip()
        elif t in ("-d", "--data", "--data-raw", "--data-binary", "--data-urlencode"):
            piece = next_token()
            if piece.startswith("@"):
                raise ValueError("File-based data (@file) is not supported.")
            data_parts.append(piece)
        elif t in ("--url",):
            url = next_token()
        elif t in ("-u", "--user"):
            userpass = next_token()
            b64 = base64.b64encode(userpass.encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {b64}"
        elif t in ("-I", "--head"):
            method = "HEAD"
        elif t in ("-G", "--get"):
            method = "GET"
        elif t.startswith("http://") or t.startswith("https://"):
            url = t
        else:
            # ignore flags we don't need (-s, -k, -L, --compressed, etc.)
            pass
        i += 1

    if not url:
        raise ValueError("No URL found in curl command.")

    body: bytes | None = None
    if data_parts:
        joined = "&".join(data_parts)
        body = joined.encode("utf-8")
        if not method:
            method = "POST"

    if not method:
        method = "GET"

    # Reasonable default if user sent JSON body without specifying a content-type
    if body and not any(k.lower() == "content-type" for k in headers.keys()):
        stripped = body.lstrip()
        if stripped.startswith(b"{") or stripped.startswith(b"["):
            headers["Content-Type"] = "application/json"
        else:
            headers["Content-Type"] = "application/x-www-form-urlencoded"

    return RequestSpec(method=method, url=url, headers=headers, body=body)


def host_allowed(url: str, allow_hosts: set[str]) -> bool:
    host = (urlsplit(url).hostname or "").strip().strip(".").lower()
    if not host:
        return False
    normalized = [normalize_allow_host(h) for h in allow_hosts]
    normalized = [h for h in normalized if h]
    allow_set = set(normalized)
    if "*" in allow_set:
        return True
    if host in allow_set:
        return True
    for entry in allow_set:
        # Support wildcard subdomain: *.example.internal
        if entry.startswith("*.") and len(entry) > 2:
            suffix = entry[1:]  # ".example.internal"
            if host.endswith(suffix) and host != suffix.lstrip("."):
                return True
        # Support suffix match: .example.internal
        if entry.startswith(".") and len(entry) > 1:
            if host.endswith(entry) and host != entry.lstrip("."):
                return True
    return False


def normalize_allow_host(entry: str) -> str | None:
    e = (entry or "").strip()
    if not e:
        return None
    if e == "*":
        return "*"
    if (e.startswith("'") and e.endswith("'")) or (e.startswith('"') and e.endswith('"')):
        e = e[1:-1].strip()
    if not e:
        return None
    if e.startswith("http://") or e.startswith("https://"):
        e = urlsplit(e).hostname or ""
    # Strip path-like input (accidental full URL without scheme)
    if "/" in e:
        e = e.split("/", 1)[0]
    # Strip port
    if ":" in e and not e.startswith("["):
        e = e.split(":", 1)[0]
    e = e.strip().strip(".").lower()
    return e or None


def try_parse_json(body: bytes | None) -> Any | None:
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except Exception:
        return None


def set_json_body(spec: RequestSpec, obj: Any) -> RequestSpec:
    headers = dict(spec.headers)
    headers["Content-Type"] = "application/json"
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return RequestSpec(method=spec.method, url=spec.url, headers=headers, body=body)


def set_url(spec: RequestSpec, url: str) -> RequestSpec:
    return RequestSpec(method=spec.method, url=url, headers=dict(spec.headers), body=spec.body)


def set_headers(spec: RequestSpec, headers: dict[str, str]) -> RequestSpec:
    return RequestSpec(method=spec.method, url=spec.url, headers=headers, body=spec.body)


def set_method(spec: RequestSpec, method: str) -> RequestSpec:
    return RequestSpec(method=method, url=spec.url, headers=dict(spec.headers), body=spec.body)


def inject_query_param(url: str, key: str, new_value: str) -> str:
    parts = urlsplit(url)
    qs = parse_qsl(parts.query, keep_blank_values=True)
    out = []
    replaced = False
    for k, v in qs:
        if k == key and not replaced:
            out.append((k, new_value))
            replaced = True
        else:
            out.append((k, v))
    if not replaced:
        out.append((key, new_value))
    new_query = urlencode(out, doseq=True)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))


def find_string_paths(obj: Any, max_paths: int) -> list[list[Any]]:
    paths: list[list[Any]] = []

    def walk(node: Any, path: list[Any]) -> None:
        if len(paths) >= max_paths:
            return
        if isinstance(node, str) and node:
            paths.append(path[:])
            return
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, path + [k])
        elif isinstance(node, list):
            for idx, v in enumerate(node):
                walk(v, path + [idx])

    walk(obj, [])
    return paths


def set_at_path(obj: Any, path: list[Any], new_value: Any) -> Any:
    if not path:
        return new_value
    head, *rest = path
    if isinstance(head, int):
        out = list(obj)
        out[head] = set_at_path(out[head], rest, new_value)
        return out
    out = dict(obj)
    out[head] = set_at_path(out.get(head), rest, new_value)
    return out


def body_contains_sql_error(body: str) -> bool:
    return any(p.search(body) for p in SQL_ERROR_PATTERNS)


def body_contains_stack_trace(body: str) -> bool:
    return any(p.search(body) for p in STACK_TRACE_PATTERNS)


def pick_interesting_headers(headers: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in headers.items():
        lk = k.lower()
        if lk in INTERESTING_HEADER_KEYS:
            out[k] = clamp_text(v, 500)
    return out


def parse_set_cookie(header_value: str) -> dict[str, Any]:
    parts = [p.strip() for p in header_value.split(";") if p.strip()]
    flags = {p.lower(): True for p in parts[1:]}
    return {
        "name": parts[0].split("=", 1)[0] if parts else "",
        "httponly": "httponly" in flags,
        "secure": "secure" in flags,
        "samesite": next((p for p in parts[1:] if p.lower().startswith("samesite=")), None),
    }

def baseline_checks(resp: ResponseObs, base_url: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    if resp.status is None:
        findings.append(
            {
                "id": "baseline_unreachable",
                "name": "Baseline request failed",
                "severity": "high",
                "result": "error",
                "evidence": resp.error or "Unknown error",
            }
        )
        for f in findings:
            f["checklistCategory"] = checklist_category_for_baseline_finding(f)
        return findings

    if resp.body_preview and body_contains_stack_trace(resp.body_preview):
        findings.append(
            {
                "id": "baseline_stack_trace",
                "name": "Stack trace / exception details in response body",
                "severity": "high",
                "result": "fail",
                "evidence": "Response body appears to contain a stack trace (may leak internals).",
            }
        )

    # Common security headers (heuristics)
    hsts = resp.headers.get("Strict-Transport-Security") or resp.headers.get("strict-transport-security")
    if urlsplit(base_url).scheme == "https" and not hsts:
        findings.append(
            {
                "id": "info_hsts_missing",
                "name": "Strict-Transport-Security header missing",
                "severity": "info",
                "result": "warn",
                "evidence": "Consider enabling HSTS for HTTPS endpoints.",
            }
        )

    xcto = resp.headers.get("X-Content-Type-Options") or resp.headers.get("x-content-type-options")
    if xcto and xcto.lower() != "nosniff":
        findings.append(
            {
                "id": "x_content_type_options",
                "name": "X-Content-Type-Options is not 'nosniff'",
                "severity": "info",
                "result": "warn",
                "evidence": clamp_text(xcto, 200),
            }
        )

    if not xcto:
        findings.append(
            {
                "id": "info_xcto_missing",
                "name": "X-Content-Type-Options header missing",
                "severity": "info",
                "result": "warn",
                "evidence": "Consider setting X-Content-Type-Options: nosniff.",
            }
        )

    xfo = resp.headers.get("X-Frame-Options") or resp.headers.get("x-frame-options")
    if not xfo:
        findings.append(
            {
                "id": "info_xfo_missing",
                "name": "X-Frame-Options header missing",
                "severity": "info",
                "result": "warn",
                "evidence": "Consider setting X-Frame-Options or CSP frame-ancestors.",
            }
        )

    csp = resp.headers.get("Content-Security-Policy") or resp.headers.get("content-security-policy")
    if not csp:
        findings.append(
            {
                "id": "info_csp_missing",
                "name": "Content-Security-Policy header missing",
                "severity": "info",
                "result": "warn",
                "evidence": "If this is a browser-facing endpoint, consider enabling CSP.",
            }
        )

    refpol = resp.headers.get("Referrer-Policy") or resp.headers.get("referrer-policy")
    if not refpol:
        findings.append(
            {
                "id": "info_referrer_policy_missing",
                "name": "Referrer-Policy header missing",
                "severity": "info",
                "result": "warn",
                "evidence": "Consider setting Referrer-Policy (e.g., strict-origin-when-cross-origin).",
            }
        )

    # Cookie flag checks (best-effort)
    set_cookie = resp.headers.get("Set-Cookie") or resp.headers.get("set-cookie")
    if set_cookie:
        info = parse_set_cookie(set_cookie)
        if not info.get("httponly"):
            findings.append(
                {
                    "id": "cookie_httponly_missing",
                    "name": "Set-Cookie missing HttpOnly",
                    "severity": "medium",
                    "result": "warn",
                    "evidence": clamp_text(set_cookie, 300),
                }
            )
        if urlsplit(base_url).scheme == "https" and not info.get("secure"):
            findings.append(
                {
                    "id": "cookie_secure_missing",
                    "name": "Set-Cookie missing Secure (HTTPS)",
                    "severity": "medium",
                    "result": "warn",
                    "evidence": clamp_text(set_cookie, 300),
                }
            )

    server_hdr = resp.headers.get("Server") or resp.headers.get("server")
    if server_hdr:
        findings.append(
            {
                "id": "info_server_header",
                "name": "Server header is present",
                "severity": "info",
                "result": "warn",
                "evidence": clamp_text(server_hdr, 200),
            }
        )

    x_powered = resp.headers.get("X-Powered-By") or resp.headers.get("x-powered-by")
    if x_powered:
        findings.append(
            {
                "id": "info_x_powered_by",
                "name": "X-Powered-By header is present",
                "severity": "info",
                "result": "warn",
                "evidence": clamp_text(x_powered, 200),
            }
        )

    aco = resp.headers.get("Access-Control-Allow-Origin") or resp.headers.get("access-control-allow-origin")
    acc = resp.headers.get("Access-Control-Allow-Credentials") or resp.headers.get("access-control-allow-credentials")
    if aco == "*" and (acc or "").lower() == "true":
        findings.append(
            {
                "id": "cors_star_with_credentials",
                "name": "CORS allows '*' with credentials",
                "severity": "medium",
                "result": "fail",
                "evidence": "Access-Control-Allow-Origin: * and Access-Control-Allow-Credentials: true",
            }
        )
    elif aco == "*":
        findings.append(
            {
                "id": "cors_star",
                "name": "CORS allows '*' origin",
                "severity": "info",
                "result": "warn",
                "evidence": "Access-Control-Allow-Origin: *",
            }
        )

    if resp.body_preview and body_contains_sql_error(resp.body_preview):
        findings.append(
            {
                "id": "baseline_sql_error",
                "name": "SQL error string in response body",
                "severity": "high",
                "result": "fail",
                "evidence": "Response contains SQL error patterns (may reveal internals).",
            }
        )

    # Attach OWASP-style checklist buckets to baseline findings.
    for f in findings:
        f["checklistCategory"] = checklist_category_for_baseline_finding(f)

    return findings


def generate_security_tests(
    base_spec: RequestSpec,
    base_resp: ResponseObs,
    *,
    max_mutations: int,
    rate_limit_count: int,
    depth: str,
    read_only: bool,
    allow_unsafe_methods: bool,
) -> list[dict[str, Any]]:
    tests: list[dict[str, Any]] = []
    is_deep = str(depth).lower() == "deep"
    base_method = base_spec.method.upper()
    safe_methods = {"GET", "HEAD", "OPTIONS"}

    def add_headers_to_spec(spec: RequestSpec, extra: dict[str, str]) -> RequestSpec:
        headers = dict(spec.headers)
        headers.update(extra)
        return set_headers(spec, headers)

    # Auth removal check (heuristic)
    auth_like = [k for k in base_spec.headers.keys() if k.lower() in ("authorization", "cookie", "x-api-key")]
    if auth_like:
        new_headers = dict(base_spec.headers)
        for k in auth_like:
            new_headers.pop(k, None)
        tests.append(
            {
                "id": "auth_missing",
                "name": "Missing auth headers",
                "severity": "high",
                "category": "auth",
                "type": "request",
                "spec": set_headers(base_spec, new_headers).sanitized(),
                "run_spec": set_headers(base_spec, new_headers),
                "explain": "Removes Authorization/Cookie/X-Api-Key and checks if the API still succeeds.",
            }
        )

    # Safe method probe
    if base_method == "GET":
        tests.append(
            {
                "id": "method_probe_head",
                "name": "Method probe (HEAD)",
                "severity": "info",
                "category": "methods",
                "type": "request",
                "spec": set_method(base_spec, "HEAD").sanitized(),
                "run_spec": set_method(base_spec, "HEAD"),
                "explain": "Tries HEAD (typically safe) to see if the endpoint behaves consistently.",
            }
        )
    else:
        tests.append(
            {
                "id": "method_probe_options",
                "name": "Method probe (OPTIONS)",
                "severity": "info",
                "category": "methods",
                "type": "request",
                "spec": set_method(base_spec, "OPTIONS").sanitized(),
                "run_spec": set_method(base_spec, "OPTIONS"),
                "explain": "Tries OPTIONS (typically safe) to see if allowed methods are exposed.",
            }
        )

    # Unsafe method tampering (opt-in)
    if is_deep and allow_unsafe_methods and not read_only:
        alt_method = "POST" if base_method == "GET" else "GET"
        tests.append(
            {
                "id": "method_tamper",
                "name": f"Method tampering ({alt_method})",
                "severity": "medium",
                "category": "methods",
                "type": "request",
                "spec": set_method(base_spec, alt_method).sanitized(),
                "run_spec": set_method(base_spec, alt_method),
                "explain": "Opt-in: tries a potentially unsafe different HTTP method to spot unexpected behavior.",
            }
        )

    # CORS probes (browser-facing misconfigurations)
    if is_deep and base_method in safe_methods:
        origin = "https://evil.example"
        tests.append(
            {
                "id": "cors_origin_probe",
                "name": "CORS origin probe",
                "severity": "medium",
                "category": "cors",
                "type": "request",
                "spec": add_headers_to_spec(base_spec, {"Origin": origin}).sanitized(),
                "run_spec": add_headers_to_spec(base_spec, {"Origin": origin}),
                "detect": {"corsOrigin": origin},
                "explain": "Sends an Origin header and checks for permissive CORS (heuristic).",
            }
        )
        req_hdrs = [k for k in base_spec.headers.keys() if k.lower() not in ("host", "content-length")]
        tests.append(
            {
                "id": "cors_preflight_probe",
                "name": "CORS preflight probe (OPTIONS)",
                "severity": "high",
                "category": "cors",
                "type": "request",
                "spec": add_headers_to_spec(
                    set_method(base_spec, "OPTIONS"),
                    {
                        "Origin": origin,
                        "Access-Control-Request-Method": base_method,
                        "Access-Control-Request-Headers": ", ".join(req_hdrs[:10]),
                    },
                ).sanitized(),
                "run_spec": add_headers_to_spec(
                    set_method(base_spec, "OPTIONS"),
                    {
                        "Origin": origin,
                        "Access-Control-Request-Method": base_method,
                        "Access-Control-Request-Headers": ", ".join(req_hdrs[:10]),
                    },
                ),
                "detect": {"corsPreflight": {"origin": origin, "method": base_method}},
                "explain": "Sends an OPTIONS preflight and checks Access-Control-Allow-* headers.",
            }
        )

    # SQL injection probes on query params
    parts = urlsplit(base_spec.url)
    qs = parse_qsl(parts.query, keep_blank_values=True)
    sqli_payloads = [
        "' OR 1=1--",
        "\" OR 1=1--",
    ]
    reflect_payloads = [
        "<svg/onload=alert(1)>",
    ]
    deep_payloads = [
        ";id",
        "{{7*7}}",
        "*)|(uid=*))(|(uid=*",
        '{"$ne":null}',
    ]
    for (k, v) in qs[: max_mutations]:
        for p in sqli_payloads:
            mutated = inject_query_param(base_spec.url, k, f"{v}{p}")
            tests.append(
                {
                    "id": f"sqli_qs_{k}",
                    "name": f"SQLi probe (query param: {k})",
                    "severity": "high",
                    "category": "injection",
                    "type": "request",
                    "spec": set_url(base_spec, mutated).sanitized(),
                    "run_spec": set_url(base_spec, mutated),
                    "explain": "Appends a basic SQLi string and checks for 5xx / SQL error patterns.",
                }
            )
        for p in reflect_payloads:
            mutated = inject_query_param(base_spec.url, k, f"{v}{p}")
            tests.append(
                {
                    "id": f"reflect_qs_{k}",
                    "name": f"Reflection probe (query param: {k})",
                    "severity": "medium",
                    "category": "injection",
                    "type": "request",
                    "spec": set_url(base_spec, mutated).sanitized(),
                    "run_spec": set_url(base_spec, mutated),
                    "detect": {"needle": p},
                    "explain": "Checks if the injected marker is reflected in the response body (heuristic).",
                }
            )
        if is_deep:
            for p in deep_payloads[:2]:
                mutated = inject_query_param(base_spec.url, k, f"{v}{p}")
                tests.append(
                    {
                        "id": f"deep_qs_{k}",
                        "name": f"Deep probe (query param: {k})",
                        "severity": "medium",
                        "category": "injection",
                        "type": "request",
                        "spec": set_url(base_spec, mutated).sanitized(),
                        "run_spec": set_url(base_spec, mutated),
                        "explain": "Tries additional generic injection payloads (cmd/SSTI/LDAP/NoSQL-style strings).",
                    }
                )

    # JSON body string field probes
    body_json = try_parse_json(base_spec.body)
    if body_json is not None and isinstance(body_json, (dict, list)):
        string_paths = find_string_paths(body_json, max_mutations)
        for path in string_paths:
            for p in sqli_payloads:
                mutated_obj = set_at_path(body_json, path, f"{get_at_path(body_json, path)}{p}")
                mutated_spec = set_json_body(base_spec, mutated_obj)
                tests.append(
                    {
                        "id": f"sqli_json_{'_'.join(map(str, path))}",
                        "name": f"SQLi probe (JSON field: {'.'.join(map(str, path))})",
                        "severity": "high",
                        "category": "injection",
                        "type": "request",
                        "spec": mutated_spec.sanitized(),
                        "run_spec": mutated_spec,
                        "explain": "Appends a basic SQLi string in a JSON string field.",
                    }
                )
            for p in reflect_payloads:
                mutated_obj = set_at_path(body_json, path, f"{get_at_path(body_json, path)}{p}")
                mutated_spec = set_json_body(base_spec, mutated_obj)
                tests.append(
                    {
                        "id": f"reflect_json_{'_'.join(map(str, path))}",
                        "name": f"Reflection probe (JSON field: {'.'.join(map(str, path))})",
                        "severity": "medium",
                        "category": "injection",
                        "type": "request",
                        "spec": mutated_spec.sanitized(),
                        "run_spec": mutated_spec,
                        "detect": {"needle": p},
                        "explain": "Checks if the injected marker is reflected in the response body (heuristic).",
                    }
                )
            if is_deep:
                mutated_obj = set_at_path(body_json, path, f"{get_at_path(body_json, path)}{deep_payloads[0]}")
                mutated_spec = set_json_body(base_spec, mutated_obj)
                tests.append(
                    {
                        "id": f"deep_json_{'_'.join(map(str, path))}",
                        "name": f"Deep probe (JSON field: {'.'.join(map(str, path))})",
                        "severity": "medium",
                        "category": "injection",
                        "type": "request",
                        "spec": mutated_spec.sanitized(),
                        "run_spec": mutated_spec,
                        "explain": "Tries additional generic injection payloads in a JSON string field.",
                    }
                )

        # Content-Type confusion (deep)
        if is_deep and base_method not in safe_methods:
            headers = dict(base_spec.headers)
            headers["Content-Type"] = "text/plain"
            tests.append(
                {
                    "id": "content_type_confusion_plain",
                    "name": "Content-Type confusion (text/plain)",
                    "severity": "medium",
                    "category": "protocol",
                    "type": "request",
                    "spec": set_headers(base_spec, headers).sanitized(),
                    "run_spec": set_headers(base_spec, headers),
                    "detect": {"baselineStatusCompare": True},
                    "explain": "Sends the same body but with Content-Type: text/plain to see if validation is bypassed (heuristic).",
                }
            )

    # Open redirect probe (only checks 3xx + Location; does not follow redirects)
    redirect_keys = {
        "next",
        "url",
        "redirect",
        "redirect_uri",
        "return",
        "returnurl",
        "return_url",
        "continue",
        "destination",
        "dest",
        "callback",
        "cb",
    }
    example = "https://example.com/"
    qs_keys = [k for (k, _v) in qs]
    candidates = [k for k in qs_keys if k.lower() in redirect_keys]
    key = candidates[0] if candidates else "next"
    mutated = inject_query_param(base_spec.url, key, example)
    tests.append(
        {
            "id": "open_redirect_probe",
            "name": f"Open redirect probe (param: {key})",
            "severity": "high",
            "category": "redirect",
            "type": "request_no_redirect",
            "spec": set_url(base_spec, mutated).sanitized(),
            "run_spec": set_url(base_spec, mutated),
            "detect": {"locationMustContain": "example.com"},
            "explain": "Sends a request without following redirects and checks if Location points to an external domain.",
        }
    )

    # Very small rate-limit signal (non-invasive)
    if rate_limit_count > 1:
        tests.append(
            {
                "id": "rate_limit_signal",
                "name": f"Rate limiting signal ({rate_limit_count} quick requests)",
                "severity": "info",
                "category": "rate",
                "type": "rate",
                "count": rate_limit_count,
                "run_spec": base_spec,
                "spec": base_spec.sanitized(),
                "explain": "Sends a few quick baseline requests and checks for 429 responses.",
            }
        )

    # Attach OWASP-style checklist buckets to generated tests.
    for t in tests:
        t["checklistCategory"] = checklist_category_for_test(t)

    return tests


def get_at_path(obj: Any, path: list[Any]) -> Any:
    cur = obj
    for p in path:
        if isinstance(p, int):
            cur = cur[p]
        else:
            cur = cur[p]
    return cur


def evaluate_test(
    test: dict[str, Any],
    *,
    base_resp: ResponseObs,
    resp: ResponseObs | None,
    rate_codes: list[int] | None = None,
) -> dict[str, Any]:
    if test["type"] == "rate":
        codes = rate_codes or []
        has_429 = any(c == 429 for c in codes)
        return {
            "id": test["id"],
            "name": test["name"],
            "severity": test["severity"],
            "result": "pass" if has_429 else "warn",
            "evidence": f"Status codes: {codes}",
        }

    if resp is None:
        return {
            "id": test["id"],
            "name": test["name"],
            "severity": test["severity"],
            "result": "error",
            "evidence": "No response",
        }

    if resp.status is None:
        return {
            "id": test["id"],
            "name": test["name"],
            "severity": test["severity"],
            "result": "error",
            "evidence": resp.error or "Unknown error",
        }

    if test["id"] == "auth_missing":
        base_ok = (base_resp.status or 0) < 400
        missing_ok = resp.status < 400
        if base_ok and missing_ok:
            return {
                "id": test["id"],
                "name": test["name"],
                "severity": "high",
                "result": "fail",
                "evidence": f"Baseline {base_resp.status}, missing-auth {resp.status}",
            }
        return {
            "id": test["id"],
            "name": test["name"],
            "severity": test["severity"],
            "result": "pass",
            "evidence": f"Baseline {base_resp.status}, missing-auth {resp.status}",
        }

    if resp.status >= 500:
        return {
            "id": test["id"],
            "name": test["name"],
            "severity": test["severity"],
            "result": "fail",
            "evidence": f"HTTP {resp.status} (server error).",
        }

    detect = test.get("detect") or {}
    if isinstance(detect, dict) and detect.get("baselineStatusCompare"):
        base_ok = (base_resp.status or 0) < 400
        cur_ok = resp.status < 400
        if not base_ok and cur_ok:
            return {
                "id": test["id"],
                "name": test["name"],
                "severity": test["severity"],
                "result": "warn",
                "evidence": f"Baseline {base_resp.status}, this test {resp.status} (behavior changed).",
            }

    if isinstance(detect, dict) and detect.get("corsOrigin"):
        origin = str(detect.get("corsOrigin"))
        aco = resp.headers.get("Access-Control-Allow-Origin") or resp.headers.get("access-control-allow-origin") or ""
        acc = (
            resp.headers.get("Access-Control-Allow-Credentials")
            or resp.headers.get("access-control-allow-credentials")
            or ""
        )
        if aco == "*" and acc.lower() == "true":
            return {
                "id": test["id"],
                "name": test["name"],
                "severity": test["severity"],
                "result": "fail",
                "evidence": "Access-Control-Allow-Origin: * with credentials.",
            }
        if aco and aco.strip().lower() == origin.strip().lower():
            if acc.lower() == "true":
                return {
                    "id": test["id"],
                    "name": test["name"],
                    "severity": test["severity"],
                    "result": "warn",
                    "evidence": f"Origin reflected with credentials: {origin}",
                }
            return {
                "id": test["id"],
                "name": test["name"],
                "severity": test["severity"],
                "result": "warn",
                "evidence": f"Origin reflected: {origin}",
            }

    if isinstance(detect, dict) and detect.get("corsPreflight"):
        cfg = detect.get("corsPreflight") or {}
        if isinstance(cfg, dict):
            origin = str(cfg.get("origin") or "")
            method = str(cfg.get("method") or "")
            aco = resp.headers.get("Access-Control-Allow-Origin") or resp.headers.get("access-control-allow-origin") or ""
            acc = (
                resp.headers.get("Access-Control-Allow-Credentials")
                or resp.headers.get("access-control-allow-credentials")
                or ""
            )
            acm = resp.headers.get("Access-Control-Allow-Methods") or resp.headers.get("access-control-allow-methods") or ""
            vary = resp.headers.get("Vary") or resp.headers.get("vary") or ""
            if aco == "*" and acc.lower() == "true":
                return {
                    "id": test["id"],
                    "name": test["name"],
                    "severity": test["severity"],
                    "result": "fail",
                    "evidence": "Preflight indicates * with credentials.",
                }
            if aco and aco.strip().lower() == origin.strip().lower():
                if "origin" not in vary.lower():
                    return {
                        "id": test["id"],
                        "name": test["name"],
                        "severity": test["severity"],
                        "result": "warn",
                        "evidence": "Origin reflected but Vary: Origin is missing (cache risk).",
                    }
                if method and acm and method.upper() not in acm.upper() and "*" not in acm:
                    return {
                        "id": test["id"],
                        "name": test["name"],
                        "severity": test["severity"],
                        "result": "warn",
                        "evidence": f"Origin reflected; Access-Control-Allow-Methods: {clamp_text(acm, 200)}",
                    }
                return {
                    "id": test["id"],
                    "name": test["name"],
                    "severity": test["severity"],
                    "result": "warn",
                    "evidence": "Preflight allows this Origin (review CORS policy).",
                }

    if isinstance(detect, dict) and detect.get("locationMustContain"):
        needle = str(detect.get("locationMustContain"))
        loc = resp.headers.get("Location") or resp.headers.get("location") or ""
        if resp.status in (301, 302, 303, 307, 308) and needle.lower() in loc.lower():
            return {
                "id": test["id"],
                "name": test["name"],
                "severity": test["severity"],
                "result": "fail",
                "evidence": f"Redirected to: {clamp_text(loc, 300)}",
            }

    if isinstance(detect, dict) and detect.get("needle"):
        needle = str(detect.get("needle"))
        if needle and resp.body_preview and needle in resp.body_preview:
            return {
                "id": test["id"],
                "name": test["name"],
                "severity": test["severity"],
                "result": "warn",
                "evidence": "Injected marker was reflected in the response body (check for unsafe reflection).",
            }

    if resp.body_preview and body_contains_sql_error(resp.body_preview):
        return {
            "id": test["id"],
            "name": test["name"],
            "severity": test["severity"],
            "result": "fail",
            "evidence": "Response body contains SQL error patterns.",
        }

    if resp.body_preview and body_contains_stack_trace(resp.body_preview):
        return {
            "id": test["id"],
            "name": test["name"],
            "severity": test["severity"],
            "result": "fail",
            "evidence": "Response body appears to contain stack trace / exception details.",
        }

    # Heuristic: large output change compared to baseline
    base_len = len(base_resp.body_preview or "")
    cur_len = len(resp.body_preview or "")
    if base_len > 0 and cur_len > 0:
        ratio = cur_len / max(base_len, 1)
        if ratio >= 1.8 or ratio <= 0.55:
            return {
                "id": test["id"],
                "name": test["name"],
                "severity": test["severity"],
                "result": "warn",
                "evidence": f"Body length changed notably (baseline {base_len}, test {cur_len}).",
            }

    return {
        "id": test["id"],
        "name": test["name"],
        "severity": test["severity"],
        "result": "pass",
        "evidence": f"HTTP {resp.status}, {resp.duration_ms}ms",
    }


class ApiSecTesterHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, directory: str | None = None, **kwargs: Any) -> None:
        base = Path(__file__).resolve().parent
        ui_dir = base / "ui"
        super().__init__(*args, directory=str(ui_dir), **kwargs)

    def do_GET(self) -> None:
        if self.path.startswith("/demo/"):
            self.handle_demo()
            return
        super().do_GET()

    def handle_demo(self) -> None:
        parts = urlsplit(self.path)
        path = parts.path

        # Demo endpoint: requires "Authorization: Bearer demo"
        auth = self.headers.get("Authorization", "")
        if auth != "Bearer demo":
            json_response(
                self,
                401,
                {
                    "ok": False,
                    "error": "Unauthorized",
                    "hint": 'Use header: Authorization: Bearer demo',
                },
            )
            return

        if path.startswith("/demo/api/v1/fare-families/"):
            code = path.rsplit("/", 1)[-1] or "UNKNOWN"
            query = dict(parse_qsl(parts.query, keep_blank_values=True))
            json_response(
                self,
                200,
                {
                    "ok": True,
                    "demo": True,
                    "fareFamilyCode": code,
                    "query": query,
                    "items": [
                        {"id": "ff_basic", "name": "Basic", "refundable": False},
                        {"id": "ff_flex", "name": "Flex", "refundable": True},
                    ],
                },
            )
            return

        json_response(
            self,
            404,
            {
                "ok": False,
                "error": "Demo endpoint not found",
                "available": ["/demo/api/v1/fare-families/{code}"],
            },
        )

    def do_POST(self) -> None:
        if self.path != "/api/run":
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return
        try:
            payload = read_json_body(self)
        except Exception:
            json_response(self, 400, {"ok": False, "error": "Invalid JSON body."})
            return

        curl = (payload.get("curl") or "").strip()
        options = payload.get("options") or {}
        if not isinstance(options, dict):
            options = {}

        if not curl:
            json_response(self, 400, {"ok": False, "error": "Provide a curl command."})
            return

        if not payload.get("hasPermission"):
            json_response(self, 400, {"ok": False, "error": "Confirm you have permission to test this API."})
            return

        try:
            base_spec = parse_curl(curl)
        except Exception as e:
            json_response(self, 400, {"ok": False, "error": f"Could not parse curl: {e}"})
            return

        depth = str(options.get("depth") or "basic").strip().lower()
        if depth not in ("basic", "deep"):
            depth = "basic"
        read_only = bool(options.get("readOnly", True))
        allow_unsafe_methods = bool(options.get("allowUnsafeMethods", False))
        if read_only:
            allow_unsafe_methods = False
            if base_spec.method.upper() not in ("GET", "HEAD", "OPTIONS"):
                json_response(
                    self,
                    400,
                    {
                        "ok": False,
                        "error": "Read-only mode blocks non-GET/HEAD/OPTIONS requests. Disable read-only to test this curl.",
                        "method": base_spec.method,
                    },
                )
                return

        allow_hosts = set(options.get("allowHosts") or [])
        if not allow_hosts:
            allow_hosts = {"localhost", "127.0.0.1", "::1"}

        if not host_allowed(base_spec.url, allow_hosts):
            json_response(
                self,
                400,
                {
                    "ok": False,
                    "error": f"Host not allowed. Add it to the allowlist first.",
                    "host": urlsplit(base_spec.url).hostname,
                    "allowHosts": sorted(list(allow_hosts)),
                },
            )
            return

        timeout_s = max(1.0, min(float(options.get("timeoutSeconds") or 10.0), 60.0))
        max_mutations = max(0, min(int(options.get("maxMutations") or 6), 25))
        max_requests = max(1, min(int(options.get("maxRequests") or 20), 60))
        rate_limit_count = max(0, min(int(options.get("rateLimitCount") or 0), 20))

        base_resp = send_request(base_spec, timeout_s=timeout_s, follow_redirects=True)
        findings = baseline_checks(base_resp, base_spec.url)

        tests = generate_security_tests(
            base_spec,
            base_resp,
            max_mutations=max(0, min(max_mutations, 25)),
            rate_limit_count=max(0, min(rate_limit_count, 20)),
            depth=depth,
            read_only=read_only,
            allow_unsafe_methods=allow_unsafe_methods,
        )

        executed: list[dict[str, Any]] = []
        requests_used = 0

        for t in tests:
            if t["type"] == "request":
                if requests_used >= max_requests:
                    executed.append(
                        {
                            "id": t["id"],
                            "name": t["name"],
                            "severity": t["severity"],
                            "category": t.get("category", ""),
                            "checklistCategory": t.get("checklistCategory", checklist_category_for_test(t)),
                            "result": "skipped",
                            "evidence": "Request budget reached.",
                            "explain": t.get("explain", ""),
                        }
                    )
                    continue
                resp = send_request(t["run_spec"], timeout_s=timeout_s, follow_redirects=True)
                requests_used += 1
                executed.append(
                    {
                        **evaluate_test(t, base_resp=base_resp, resp=resp),
                        "type": t["type"],
                        "category": t.get("category", ""),
                        "checklistCategory": t.get("checklistCategory", checklist_category_for_test(t)),
                        "explain": t.get("explain", ""),
                        "request": t["spec"],
                        "response": {
                            "status": resp.status,
                            "duration_ms": resp.duration_ms,
                            "headers": pick_interesting_headers(resp.headers),
                            "body_preview": clamp_text(resp.body_preview or "", 2000),
                            "error": resp.error,
                        },
                    }
                )
            elif t["type"] == "request_no_redirect":
                if requests_used >= max_requests:
                    executed.append(
                        {
                            "id": t["id"],
                            "name": t["name"],
                            "severity": t["severity"],
                            "category": t.get("category", ""),
                            "checklistCategory": t.get("checklistCategory", checklist_category_for_test(t)),
                            "result": "skipped",
                            "evidence": "Request budget reached.",
                            "explain": t.get("explain", ""),
                        }
                    )
                    continue
                resp = send_request(t["run_spec"], timeout_s=timeout_s, follow_redirects=False)
                requests_used += 1
                executed.append(
                    {
                        **evaluate_test(t, base_resp=base_resp, resp=resp),
                        "type": t["type"],
                        "category": t.get("category", ""),
                        "checklistCategory": t.get("checklistCategory", checklist_category_for_test(t)),
                        "explain": t.get("explain", ""),
                        "request": t["spec"],
                        "response": {
                            "status": resp.status,
                            "duration_ms": resp.duration_ms,
                            "headers": pick_interesting_headers(resp.headers),
                            "error": resp.error,
                        },
                    }
                )
            elif t["type"] == "rate":
                count = int(t.get("count") or 0)
                codes: list[int] = []
                for _ in range(min(count, max(0, max_requests - requests_used))):
                    r = send_request(t["run_spec"], timeout_s=timeout_s, follow_redirects=True)
                    requests_used += 1
                    if r.status is not None:
                        codes.append(int(r.status))
                executed.append(
                    {
                        **evaluate_test(t, base_resp=base_resp, resp=base_resp, rate_codes=codes),
                        "type": t["type"],
                        "category": t.get("category", ""),
                        "checklistCategory": t.get("checklistCategory", checklist_category_for_test(t)),
                        "explain": t.get("explain", ""),
                        "request": t["spec"],
                    }
                )

        def counts(items: list[dict[str, Any]], result: str) -> int:
            return sum(1 for x in items if x.get("result") == result)

        report = {
            "ok": True,
            "generatedAt": utc_now_iso(),
            "request": base_spec.sanitized(),
            "baseline": {
                "status": base_resp.status,
                "duration_ms": base_resp.duration_ms,
                "headers": base_resp.headers,
                "body_preview": clamp_text(base_resp.body_preview or "", 4000),
                "error": base_resp.error,
            },
            "baselineFindings": findings,
            "tests": executed,
            "summary": {
                "requestsUsed": requests_used,
                "pass": counts(executed, "pass"),
                "warn": counts(executed, "warn"),
                "fail": counts(executed, "fail"),
                "error": counts(executed, "error"),
                "skipped": counts(executed, "skipped"),
            },
        }

        json_response(self, 200, report)


def main() -> None:
    host = "127.0.0.1"
    port = 8787
    server = ThreadingHTTPServer((host, port), ApiSecTesterHandler)
    print(f"API Security Tester running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
