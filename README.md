# PageForge Agent

PageForge Agent is an AI-native Vue 3 page builder. The agent edits a structured page model, while users can inspect and later manipulate the same model through a visual editor.

## Current milestone

M0 establishes the contracts and a runnable foundation:

- Vue 3 component registry and recursive page renderer.
- A shared page behavior contract for state, events, conditions, and repeat bindings.
- FastAPI endpoints for component discovery, example pages, and semantic validation.
- A sample page consumed by both frontend and backend.

The visual drag-and-drop editor and LangGraph workflow arrive in later milestones.

## Repository layout

```text
contracts/          Shared component manifests and example page documents
backend/            FastAPI application
frontend/           Vue 3 + TypeScript application
docs/               Architecture and delivery plan
```

## Run locally

Backend:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".\backend[dev]"
uvicorn app.main:app --reload --app-dir backend
```

Frontend:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The API runs at `http://localhost:8000`.

## Verify

```powershell
cd backend
python -m pytest

cd ..\frontend
npm run build
```

