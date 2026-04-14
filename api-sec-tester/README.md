# API Security Tester (Curl → UI Report)

Local web app that:

1. Takes a `curl` command as input
2. Generates a small set of low-impact security test cases (heuristics)
3. Executes them server-side
4. Shows a report in the UI (and lets you download JSON), including OWASP-style checklist categories for each check

## Run

```bash
cd api-sec-tester
python3 server.py
```

Then open `http://127.0.0.1:8787` in Chrome.

## Notes / Limitations

- Hosts are restricted by an allowlist (defaults to `localhost` + `127.0.0.1`). You can also explicitly allow any host by using `*` in the allowlist (UI: “Allow any host”).
- The UI supports **Basic** and **Deep** scan depth. Deep runs more probes and may require increasing the request budget.
- “Read-only mode” blocks non-GET/HEAD/OPTIONS curls (recommended for safety). You can disable it if you intentionally want to test write endpoints.
- This is not a full scanner; it uses basic checks and heuristics (false positives/negatives are possible).
- It does **not** execute shell commands; it parses the curl command and sends HTTP requests directly.
