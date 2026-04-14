/* eslint-disable no-alert */
(() => {
  const STORAGE_KEY = "todo_list.v1";

  /** @typedef {{id:string,text:string,notes:string,tags:string[],priority:1|2|3,startDate:string|null,dueDate:string|null,createdAt:string,completedAt:string|null}} Task */

  const el = {
    addForm: document.getElementById("addForm"),
    taskText: document.getElementById("taskText"),
    taskStart: document.getElementById("taskStart"),
    taskDue: document.getElementById("taskDue"),
    taskPriority: document.getElementById("taskPriority"),
    taskTags: document.getElementById("taskTags"),
    statusLine: document.getElementById("statusLine"),
    searchInput: document.getElementById("searchInput"),
    sortSelect: document.getElementById("sortSelect"),
    clearCompletedBtn: document.getElementById("clearCompletedBtn"),
    purgeBtn: document.getElementById("purgeBtn"),
    exportBtn: document.getElementById("exportBtn"),
    importInput: document.getElementById("importInput"),
    taskList: document.getElementById("taskList"),
    emptyState: document.getElementById("emptyState"),
    summaryText: document.getElementById("summaryText"),
    editDialog: document.getElementById("editDialog"),
    editForm: document.getElementById("editForm"),
    editId: document.getElementById("editId"),
    editText: document.getElementById("editText"),
    editNotes: document.getElementById("editNotes"),
    editStart: document.getElementById("editStart"),
    editDue: document.getElementById("editDue"),
    editPriority: document.getElementById("editPriority"),
    editTags: document.getElementById("editTags"),
  };

  const state = {
    /** @type {Task[]} */
    tasks: [],
    filter: "all", // all | active | completed
    search: "",
    sort: "smart",
    lastStatusTimer: null,
  };

  function nowIso() {
    return new Date().toISOString();
  }

  function uid() {
    return `${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
  }

  function normalizeTags(value) {
    return value
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean)
      .map((t) => t.toLowerCase())
      .slice(0, 12);
  }

  function formatDate(isoDate) {
    if (!isoDate) return null;
    // isoDate is "YYYY-MM-DD"
    const [y, m, d] = isoDate.split("-").map((n) => Number(n));
    if (!y || !m || !d) return null;
    // Treat as a local "date-only" value to avoid timezone day-shifts.
    const date = new Date(y, m - 1, d);
    return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "2-digit" });
  }

  function priorityLabel(priority) {
    if (priority === 3) return "High";
    if (priority === 1) return "Low";
    return "Medium";
  }

  function setStatus(message) {
    clearTimeout(state.lastStatusTimer);
    el.statusLine.textContent = message;
    state.lastStatusTimer = setTimeout(() => {
      el.statusLine.textContent = "";
    }, 2200);
  }

  function safeParse(jsonText) {
    try {
      return { ok: true, value: JSON.parse(jsonText) };
    } catch (err) {
      return { ok: false, error: err };
    }
  }

  function load() {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    const parsed = safeParse(raw);
    if (!parsed.ok) return;
    if (!parsed.value || typeof parsed.value !== "object") return;
    const tasks = Array.isArray(parsed.value.tasks) ? parsed.value.tasks : parsed.value;
    if (!Array.isArray(tasks)) return;
    state.tasks = tasks
      .map((t) => coerceTask(t))
      .filter(Boolean);
  }

  function save() {
    const payload = { version: 1, tasks: state.tasks };
    localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
  }

  /** @returns {Task|null} */
  function coerceTask(input) {
    if (!input || typeof input !== "object") return null;
    const task = /** @type {any} */ (input);
    if (typeof task.id !== "string" || typeof task.text !== "string") return null;
    const priorityNum = Number(task.priority);
    /** @type {1|2|3} */
    const priority =
      priorityNum === 1 ? 1 : priorityNum === 3 ? 3 : 2;
    const tags = Array.isArray(task.tags) ? task.tags.map(String) : [];
    return {
      id: task.id,
      text: String(task.text).slice(0, 200),
      notes: typeof task.notes === "string" ? task.notes.slice(0, 2000) : "",
      tags: tags
        .map((t) => t.trim())
        .filter(Boolean)
        .slice(0, 12),
      priority,
      startDate: typeof task.startDate === "string" && task.startDate ? task.startDate : null,
      dueDate: typeof task.dueDate === "string" && task.dueDate ? task.dueDate : null,
      createdAt: typeof task.createdAt === "string" ? task.createdAt : nowIso(),
      completedAt: typeof task.completedAt === "string" ? task.completedAt : null,
    };
  }

  function addTask({ text, startDate, dueDate, priority, tags }) {
    const trimmed = text.trim();
    if (!trimmed) return;
    /** @type {Task} */
    const task = {
      id: uid(),
      text: trimmed,
      notes: "",
      tags,
      priority,
      startDate: startDate || null,
      dueDate: dueDate || null,
      createdAt: nowIso(),
      completedAt: null,
    };
    state.tasks.unshift(task);
    save();
    render();
    setStatus("Added task.");
  }

  function toggleDone(taskId) {
    const t = state.tasks.find((x) => x.id === taskId);
    if (!t) return;
    t.completedAt = t.completedAt ? null : nowIso();
    save();
    render();
    setStatus(t.completedAt ? "Marked completed." : "Marked active.");
  }

  function deleteTask(taskId) {
    const idx = state.tasks.findIndex((x) => x.id === taskId);
    if (idx === -1) return;
    state.tasks.splice(idx, 1);
    save();
    render();
    setStatus("Deleted task.");
  }

  function clearCompleted() {
    const before = state.tasks.length;
    state.tasks = state.tasks.filter((t) => !t.completedAt);
    const removed = before - state.tasks.length;
    if (removed === 0) {
      setStatus("No completed tasks to clear.");
      return;
    }
    save();
    render();
    setStatus(`Cleared ${removed} completed task${removed === 1 ? "" : "s"}.`);
  }

  function resetAll() {
    const ok = confirm("Reset and delete ALL tasks? This cannot be undone.");
    if (!ok) return;
    state.tasks = [];
    save();
    render();
    setStatus("Reset complete.");
  }

  function openEdit(taskId) {
    const t = state.tasks.find((x) => x.id === taskId);
    if (!t) return;
    el.editId.value = t.id;
    el.editText.value = t.text;
    el.editNotes.value = t.notes;
    el.editStart.value = t.startDate || "";
    el.editDue.value = t.dueDate || "";
    el.editPriority.value = String(t.priority);
    el.editTags.value = t.tags.join(", ");
    if (typeof el.editDialog.showModal === "function") {
      el.editDialog.showModal();
      el.editText.focus();
    } else {
      alert("Your browser does not support <dialog>. Try a modern browser.");
    }
  }

  function applyEdit() {
    const taskId = el.editId.value;
    const t = state.tasks.find((x) => x.id === taskId);
    if (!t) return;
    const newText = el.editText.value.trim();
    if (!newText) return;

    t.text = newText.slice(0, 200);
    t.notes = (el.editNotes.value || "").slice(0, 2000);
    t.startDate = el.editStart.value ? el.editStart.value : null;
    t.dueDate = el.editDue.value ? el.editDue.value : null;
    const pr = Number(el.editPriority.value);
    t.priority = pr === 1 ? 1 : pr === 3 ? 3 : 2;
    t.tags = normalizeTags(el.editTags.value || "");
    save();
    render();
    setStatus("Saved changes.");
  }

  function exportJson() {
    const payload = {
      exportedAt: nowIso(),
      version: 1,
      tasks: state.tasks,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "todo-list-export.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    setStatus("Exported JSON.");
  }

  async function importJson(file) {
    const text = await file.text();
    const parsed = safeParse(text);
    if (!parsed.ok) {
      alert("Could not parse JSON file.");
      return;
    }
    const data = parsed.value;
    const tasks = Array.isArray(data?.tasks) ? data.tasks : Array.isArray(data) ? data : null;
    if (!tasks) {
      alert("JSON file does not look like a todo export.");
      return;
    }

    const incoming = tasks
      .map((t) => coerceTask(t))
      .filter(Boolean);

    const ok = confirm(
      `Import ${incoming.length} task${incoming.length === 1 ? "" : "s"}?\n\nOK = Merge with existing\nCancel = Abort`
    );
    if (!ok) return;

    const existingIds = new Set(state.tasks.map((t) => t.id));
    for (const t of incoming) {
      if (existingIds.has(t.id)) {
        t.id = uid();
      }
      state.tasks.push(t);
    }
    save();
    render();
    setStatus(`Imported ${incoming.length} task${incoming.length === 1 ? "" : "s"}.`);
  }

  function matchesFilter(task) {
    if (state.filter === "active") return !task.completedAt;
    if (state.filter === "completed") return !!task.completedAt;
    return true;
  }

  function matchesSearch(task) {
    const q = state.search.trim().toLowerCase();
    if (!q) return true;
    const hay = `${task.text}\n${task.notes}\n${task.tags.join(" ")}`.toLowerCase();
    return hay.includes(q);
  }

  function compareTasks(a, b) {
    const sort = state.sort;
    if (sort === "created_desc") return b.createdAt.localeCompare(a.createdAt);
    if (sort === "created_asc") return a.createdAt.localeCompare(b.createdAt);
    if (sort === "due_asc") {
      const ad = a.dueDate || "9999-12-31";
      const bd = b.dueDate || "9999-12-31";
      const byDue = ad.localeCompare(bd);
      if (byDue !== 0) return byDue;
      return b.createdAt.localeCompare(a.createdAt);
    }
    if (sort === "priority_desc") {
      const byP = b.priority - a.priority;
      if (byP !== 0) return byP;
      return b.createdAt.localeCompare(a.createdAt);
    }
    // smart: active first, then (due soon), then priority, then newest
    const aDone = a.completedAt ? 1 : 0;
    const bDone = b.completedAt ? 1 : 0;
    if (aDone !== bDone) return aDone - bDone;
    const ad = a.dueDate || "9999-12-31";
    const bd = b.dueDate || "9999-12-31";
    const byDue = ad.localeCompare(bd);
    if (byDue !== 0) return byDue;
    const byP = b.priority - a.priority;
    if (byP !== 0) return byP;
    return b.createdAt.localeCompare(a.createdAt);
  }

  function pillHtml(text, className) {
    return `<span class="pill ${className || ""}">${escapeHtml(text)}</span>`;
  }

  function escapeHtml(text) {
    return text
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function render() {
    const visible = state.tasks
      .filter(matchesFilter)
      .filter(matchesSearch)
      .slice()
      .sort(compareTasks);

    const total = state.tasks.length;
    const completed = state.tasks.filter((t) => !!t.completedAt).length;
    const active = total - completed;
    el.summaryText.textContent = `${active} active • ${completed} completed • ${total} total`;

    el.emptyState.hidden = visible.length !== 0;

    el.taskList.innerHTML = visible
      .map((t) => {
        const start = formatDate(t.startDate);
        const due = formatDate(t.dueDate);
        const tags = t.tags.slice(0, 6);
        const prClass = t.priority === 3 ? "priority-high" : t.priority === 1 ? "priority-low" : "";

        const meta = [
          pillHtml(`Priority: ${priorityLabel(t.priority)}`, prClass),
          start ? pillHtml(`Start: ${escapeHtml(start)}`, "") : "",
          due ? pillHtml(`Due: ${escapeHtml(due)}`, "") : "",
          tags.map((tag) => pillHtml(`#${escapeHtml(tag)}`, "")).join(""),
        ]
          .filter(Boolean)
          .join("");

        const notes = t.notes ? `<div class="notes">${escapeHtml(t.notes)}</div>` : "";
        const completedClass = t.completedAt ? "completed" : "";
        const checked = t.completedAt ? "checked" : "";
        const ariaLabel = t.completedAt
          ? `Mark "${t.text}" as active`
          : `Mark "${t.text}" as completed`;
        const safeAriaLabel = escapeHtml(ariaLabel);

        return `
          <li class="task ${completedClass}" data-task-id="${escapeHtml(t.id)}">
            <input class="task-toggle" type="checkbox" ${checked} aria-label="${safeAriaLabel}" />
            <div class="task-main">
              <div class="task-title-row">
                <p class="task-title">${escapeHtml(t.text)}</p>
              </div>
              <div class="meta">${meta}</div>
              ${notes}
            </div>
            <div class="task-actions">
              <button class="icon-btn" type="button" data-action="edit" aria-label="Edit task">
                Edit
              </button>
              <button class="icon-btn" type="button" data-action="delete" aria-label="Delete task">
                Delete
              </button>
            </div>
          </li>
        `;
      })
      .join("");
  }

  function setFilter(nextFilter) {
    state.filter = nextFilter;
    document.querySelectorAll(".chip[data-filter]").forEach((btn) => {
      const selected = btn.getAttribute("data-filter") === nextFilter;
      btn.setAttribute("aria-pressed", selected ? "true" : "false");
    });
    render();
  }

  function wireEvents() {
    el.addForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const text = el.taskText.value;
      const startDate = el.taskStart.value ? el.taskStart.value : null;
      const dueDate = el.taskDue.value ? el.taskDue.value : null;
      const pr = Number(el.taskPriority.value);
      /** @type {1|2|3} */
      const priority = pr === 1 ? 1 : pr === 3 ? 3 : 2;
      const tags = normalizeTags(el.taskTags.value || "");
      addTask({ text, startDate, dueDate, priority, tags });
      el.addForm.reset();
      el.taskPriority.value = "2";
      el.taskText.focus();
    });

    el.searchInput.addEventListener("input", () => {
      state.search = el.searchInput.value || "";
      render();
    });

    el.sortSelect.addEventListener("change", () => {
      state.sort = el.sortSelect.value;
      render();
    });

    el.clearCompletedBtn.addEventListener("click", () => {
      clearCompleted();
    });

    el.purgeBtn.addEventListener("click", () => {
      resetAll();
    });

    document.querySelectorAll(".chip[data-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        setFilter(btn.getAttribute("data-filter"));
      });
    });

    el.taskList.addEventListener("click", (e) => {
      const target = /** @type {HTMLElement} */ (e.target);
      if (target.matches(".task-toggle")) return; // handled by change event
      const row = target.closest("[data-task-id]");
      if (!row) return;
      const taskId = row.getAttribute("data-task-id");
      if (!taskId) return;

      const action = target.getAttribute("data-action");
      if (action === "edit") {
        openEdit(taskId);
        return;
      }
      if (action === "delete") {
        const ok = confirm("Delete this task?");
        if (!ok) return;
        deleteTask(taskId);
      }
    });

    el.taskList.addEventListener("change", (e) => {
      const target = /** @type {HTMLElement} */ (e.target);
      if (!target.matches(".task-toggle")) return;
      const row = target.closest("[data-task-id]");
      if (!row) return;
      const taskId = row.getAttribute("data-task-id");
      if (!taskId) return;
      toggleDone(taskId);
    });

    el.exportBtn.addEventListener("click", () => exportJson());

    el.importInput.addEventListener("change", async () => {
      const file = el.importInput.files?.[0];
      el.importInput.value = "";
      if (!file) return;
      await importJson(file);
    });

    el.editForm.addEventListener("submit", (e) => {
      // method=dialog: submit closes; we still prevent default to keep control
      e.preventDefault();
      applyEdit();
      el.editDialog.close();
    });

    el.editDialog.addEventListener("close", () => {
      el.editId.value = "";
    });

    // Basic shortcut: Ctrl/Cmd+K focuses search
    document.addEventListener("keydown", (e) => {
      const isMac = navigator.platform.toLowerCase().includes("mac");
      const key = e.key.toLowerCase();
      const mod = isMac ? e.metaKey : e.ctrlKey;
      if (mod && key === "k") {
        e.preventDefault();
        el.searchInput.focus();
      }
    });
  }

  load();
  wireEvents();
  render();
})();
