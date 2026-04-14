# Todo List (Local-First)

This is a lightweight, dependency-free todo app that runs entirely in your browser and stores your tasks in `localStorage`.

## Run

Option 1: Open `todo-list/index.html` in a browser.

Option 2 (recommended): Run a tiny local server:

```bash
cd todo-list
python3 -m http.server 8000
```

Then visit `http://localhost:8000`.

## Features

- Add tasks with start date, due date, priority, and tags
- Edit tasks (notes included)
- Search + filter (all/active/completed)
- Sort (smart/newest/oldest/due/priority)
- Export/import JSON backups

## Notes

- Data is stored per-browser. Use **Export** to back up or move tasks.
- **Reset all** permanently clears tasks (after confirmation).
