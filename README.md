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

Create the backend environment with Miniconda:

```powershell
conda create --name pageforge python=3.12 --yes
conda activate pageforge
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install --editable ".\backend"
```

Start the backend:

```powershell
conda activate pageforge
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
conda activate pageforge
python -m pytest backend

cd frontend
npm run build
```

