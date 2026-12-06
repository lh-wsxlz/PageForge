from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.schemas.page import PageDocument, ValidationResult
from app.services.component_registry import (
    load_component_document,
    load_example_page,
)
from app.services.page_validator import PageValidator


app = FastAPI(
    title="PageForge Agent API",
    version="0.1.0",
    description="Structured page generation and validation API.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

validator = PageValidator()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/components")
def components() -> dict:
    return load_component_document()


@app.get("/api/examples/welcome")
def welcome_page() -> dict:
    return load_example_page()


@app.post("/api/pages/validate", response_model=ValidationResult)
def validate_page(page: PageDocument) -> ValidationResult:
    return validator.validate(page)

