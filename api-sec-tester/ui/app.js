(() => {
  const el = {
    curlInput: document.getElementById("curlInput"),
    allowHosts: document.getElementById("allowHosts"),
    depthSelect: document.getElementById("depthSelect"),
    timeoutSeconds: document.getElementById("timeoutSeconds"),
    maxMutations: document.getElementById("maxMutations"),
    maxRequests: document.getElementById("maxRequests"),
    rateLimitCount: document.getElementById("rateLimitCount"),
    allowAnyHost: document.getElementById("allowAnyHost"),
    readOnly: document.getElementById("readOnly"),
    allowUnsafeMethods: document.getElementById("allowUnsafeMethods"),
    permissionCheck: document.getElementById("permissionCheck"),
    runBtn: document.getElementById("runBtn"),
    statusLine: document.getElementById("statusLine"),
    downloadBtn: document.getElementById("downloadBtn"),
    emptyState: document.getElementById("emptyState"),
    narrative: document.getElementById("narrative"),
    summary: document.getElementById("summary"),
    baselineDetails: document.getElementById("baselineDetails"),
    baselinePre: document.getElementById("baselinePre"),
    findingsDetails: document.getElementById("findingsDetails"),
    findingsList: document.getElementById("findingsList"),
    resultsWrap: document.getElementById("resultsWrap"),
    resultsBody: document.getElementById("resultsBody"),
  };

  let lastReport = null;

  function setStatus(text) {
    el.statusLine.textContent = text || "";
  }

  function escapeHtml(text) {
    return String(text)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function normalizeAllowHost(entry) {
    let e = String(entry || "").trim();
    if (!e) return null;
    if (
      (e.startsWith("'") && e.endsWith("'") && e.length >= 2) ||
      (e.startsWith('"') && e.endsWith('"') && e.length >= 2)
    ) {
      e = e.slice(1, -1).trim();
    }
    if (!e) return null;
    try {
      if (e.startsWith("http://") || e.startsWith("https://")) {
        e = new URL(e).hostname;
      }
    } catch {
      // ignore
    }
    if (e.includes("/")) e = e.split("/", 1)[0];
    if (e.includes(":") && !e.startsWith("[")) e = e.split(":", 1)[0];
    e = e.trim().replace(/\.+$/, "").toLowerCase();
    return e || null;
  }

  function parseAllowHosts(value) {
    return String(value || "")
      .split(/[,\s]+/g)
      .map((s) => normalizeAllowHost(s))
      .filter(Boolean);
  }

  function pill(label, klass) {
    return `<span class="pill ${klass}">${escapeHtml(label)}</span>`;
  }

  function badge(label, klass) {
    return `<span class="badge ${klass}">${escapeHtml(label)}</span>`;
  }

  function downloadJson(filename, data) {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function renderReport(report) {
    lastReport = report;
    el.downloadBtn.disabled = false;

    el.emptyState.hidden = true;
    el.narrative.hidden = false;
    el.summary.hidden = false;
    el.baselineDetails.hidden = false;
    el.findingsDetails.hidden = false;
    el.resultsWrap.hidden = false;

    const s = report.summary || {};
    el.summary.innerHTML = [
      pill(`Requests used: ${s.requestsUsed ?? 0}`, ""),
      pill(`Pass: ${s.pass ?? 0}`, "pass"),
      pill(`Warn: ${s.warn ?? 0}`, "warn"),
      pill(`Fail: ${s.fail ?? 0}`, "fail"),
      pill(`Error: ${s.error ?? 0}`, "error"),
      pill(`Skipped: ${s.skipped ?? 0}`, "skipped"),
    ].join("");

    const tests = Array.isArray(report.tests) ? report.tests : [];
    const baselineStatus = report.baseline?.status ?? null;
    const baselineError = report.baseline?.error ?? null;
    const fails = tests.filter((t) => String(t.result || "").toLowerCase() === "fail");
    const warns = tests.filter((t) => String(t.result || "").toLowerCase() === "warn");
    const errors = tests.filter((t) => String(t.result || "").toLowerCase() === "error");

    const topItems = (items, max = 6) =>
      items.slice(0, max).map((t) => {
        const sev = String(t.severity || "info").toUpperCase();
        const name = t.name || t.id || "Test";
        const evidence = t.evidence || "";
        return `<li>${badge(String(t.result || "").toUpperCase(), String(t.result || "").toLowerCase())} ${badge(
          sev,
          ""
        )} <strong>${escapeHtml(name)}</strong> — ${escapeHtml(evidence)}</li>`;
      });

    const interpretation = `<div class="box">
      <div class="box-title">How to read this report</div>
      <ul>
        <li><strong>FAIL</strong>: likely security issue signal (needs investigation).</li>
        <li><strong>WARN</strong>: suspicious behavior / potential weakness (review context).</li>
        <li><strong>PASS</strong>: this specific check didn’t find an issue.</li>
        <li><strong>ERROR/SKIPPED</strong>: test couldn’t run (network/allowlist/budget).</li>
      </ul>
    </div>`;

    const baselineBox = `<div class="box">
      <div class="box-title">Baseline</div>
      <ul>
        <li>Status: ${escapeHtml(baselineStatus === null ? "N/A" : String(baselineStatus))}${
          baselineError ? ` — ${escapeHtml(String(baselineError))}` : ""
        }</li>
        <li>Endpoint: <code>${escapeHtml(report.request?.url || "")}</code></li>
      </ul>
    </div>`;

    const highlights = `<div class="box">
      <div class="box-title">Highlights</div>
      ${
        baselineStatus === null
          ? `<div>Baseline request failed; fix connectivity/auth/host allowlist before trusting results.</div>`
          : ""
      }
      ${
        fails.length === 0 && warns.length === 0 && errors.length === 0
          ? `<div>No notable issues detected by these heuristic tests.</div>`
          : `<ul>
              ${topItems(fails)}
              ${topItems(warns)}
              ${topItems(errors)}
            </ul>`
      }
    </div>`;

    el.narrative.innerHTML = interpretation + baselineBox + highlights;

    el.baselinePre.textContent = JSON.stringify(
      {
        request: report.request,
        baseline: {
          status: report.baseline?.status,
          duration_ms: report.baseline?.duration_ms,
          error: report.baseline?.error,
          headers: report.baseline?.headers,
          body_preview: report.baseline?.body_preview,
        },
      },
      null,
      2
    );

    const findings = Array.isArray(report.baselineFindings) ? report.baselineFindings : [];
    el.findingsList.innerHTML =
      findings.length === 0
        ? `<div class="item">No baseline findings.</div>`
        : findings
            .map((f) => {
              const cat = f.checklistCategory || f.category || "";
              return `<div class="item">
                <div>${badge((f.result || "info").toUpperCase(), (f.result || "info").toLowerCase())} ${badge(
                (f.severity || "info").toUpperCase(),
                ""
              )}</div>
                <div style="margin-top:6px;"><strong>${escapeHtml(f.name || f.id)}</strong></div>
                ${cat ? `<div style="margin-top:6px;color:rgba(255,255,255,0.72)">Category: ${escapeHtml(cat)}</div>` : ""}
                <div style="margin-top:6px;color:rgba(255,255,255,0.72)">${escapeHtml(f.evidence || "")}</div>
              </div>`;
            })
            .join("");

    el.resultsBody.innerHTML =
      tests.length === 0
        ? `<tr><td colspan="5">No tests executed.</td></tr>`
        : tests
            .map((t) => {
              const result = String(t.result || "info").toLowerCase();
              const severity = String(t.severity || "info").toLowerCase();
              const category = String(t.checklistCategory || t.category || "");
              return `<tr>
                <td>${badge(result.toUpperCase(), result)}</td>
                <td>${escapeHtml(severity.toUpperCase())}</td>
                <td>${escapeHtml(category || "-")}</td>
                <td>
                  <div><strong>${escapeHtml(t.name || t.id)}</strong></div>
                  ${
                    t.explain
                      ? `<div style="margin-top:6px;color:rgba(255,255,255,0.72)">${escapeHtml(
                          t.explain
                        )}</div>`
                      : ""
                  }
                  ${
                    t.request
                      ? `<details class="details"><summary>Request</summary><pre class="pre">${escapeHtml(
                          JSON.stringify(t.request, null, 2)
                        )}</pre></details>`
                      : ""
                  }
                  ${
                    t.response
                      ? `<details class="details"><summary>Response</summary><pre class="pre">${escapeHtml(
                          JSON.stringify(t.response, null, 2)
                        )}</pre></details>`
                      : ""
                  }
                </td>
                <td>${escapeHtml(t.evidence || "")}</td>
              </tr>`;
            })
            .join("");
  }

  async function run() {
    const curl = (el.curlInput.value || "").trim();
    if (!curl) {
      setStatus("Paste a curl command first.");
      el.curlInput.focus();
      return;
    }
    if (!el.permissionCheck.checked) {
      setStatus("Confirm you have permission to test this API.");
      el.permissionCheck.focus();
      return;
    }

    el.runBtn.disabled = true;
    el.downloadBtn.disabled = true;
    setStatus("Running tests…");

    try {
      const allowHosts = el.allowAnyHost?.checked ? ["*"] : parseAllowHosts(el.allowHosts.value);
      const depth = String(el.depthSelect?.value || "basic");
      const readOnly = !!el.readOnly?.checked;
      const allowUnsafeMethods = !!el.allowUnsafeMethods?.checked;
      const res = await fetch("/api/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          curl,
          hasPermission: true,
          options: {
            allowHosts,
            depth,
            readOnly,
            allowUnsafeMethods,
            timeoutSeconds: Number(el.timeoutSeconds.value || 10),
            maxMutations: Number(el.maxMutations.value || 6),
            maxRequests: Number(el.maxRequests.value || 20),
            rateLimitCount: Number(el.rateLimitCount.value || 0),
          },
        }),
      });
      const data = await res.json().catch(() => null);
      if (!res.ok || !data?.ok) {
        const message = data?.error || `Request failed (HTTP ${res.status})`;
        setStatus(message);
        return;
      }
      renderReport(data);
      setStatus("Done.");
    } catch (err) {
      setStatus(String(err));
    } finally {
      el.runBtn.disabled = false;
    }
  }

  el.runBtn.addEventListener("click", () => run());
  el.downloadBtn.addEventListener("click", () => {
    if (!lastReport) return;
    downloadJson("api-security-report.json", lastReport);
  });

  function syncAllowAnyHost() {
    const checked = !!el.allowAnyHost?.checked;
    el.allowHosts.disabled = checked;
    el.allowHosts.style.opacity = checked ? "0.6" : "1";
  }

  el.allowAnyHost?.addEventListener("change", () => syncAllowAnyHost());
  syncAllowAnyHost();

  function syncSafetyOptions() {
    const depth = String(el.depthSelect?.value || "basic");
    const readOnly = !!el.readOnly?.checked;
    const allowUnsafeAllowed = depth === "deep" && !readOnly;
    if (el.allowUnsafeMethods) {
      el.allowUnsafeMethods.disabled = !allowUnsafeAllowed;
      if (el.allowUnsafeMethods.parentElement) {
        el.allowUnsafeMethods.parentElement.style.opacity = allowUnsafeAllowed ? "1" : "0.6";
      }
      if (!allowUnsafeAllowed) el.allowUnsafeMethods.checked = false;
    }
  }

  el.depthSelect?.addEventListener("change", () => syncSafetyOptions());
  el.readOnly?.addEventListener("change", () => syncSafetyOptions());
  syncSafetyOptions();

  // Ctrl/Cmd+Enter to run
  document.addEventListener("keydown", (e) => {
    const isMac = navigator.platform.toLowerCase().includes("mac");
    const mod = isMac ? e.metaKey : e.ctrlKey;
    if (mod && e.key === "Enter") {
      e.preventDefault();
      run();
    }
  });
})();
