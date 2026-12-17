from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.page import ContractModel


SEMVER_PATTERN = r"^\d+\.\d+\.\d+$"
SCRIPT_ID_PATTERN = r"^script\.[a-z0-9][a-z0-9._-]*$"
API_ID_PATTERN = r"^api\.[a-z0-9][a-z0-9._-]*$"


def _validate_api_path(value: str) -> str:
    normalized = value.strip()
    lowered = normalized.casefold()
    if (
        not normalized.startswith("/")
        or normalized.startswith("//")
        or "://" in normalized
        or "\\" in normalized
        or "?" in normalized
        or "#" in normalized
        or ".." in normalized.split("/")
        or any(
            encoded in lowered
            for encoded in ("%2e", "%2f", "%5c")
        )
        or any(ord(char) < 32 for char in normalized)
    ):
        raise ValueError(
            "API path must be a relative absolute path such as /api/login."
        )
    return normalized


def _validate_public_headers(value: dict[str, str]) -> dict[str, str]:
    forbidden = {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "host",
    }
    result: dict[str, str] = {}
    for raw_name, raw_value in value.items():
        name = raw_name.strip()
        header_value = raw_value.strip()
        if not name or any(char in name for char in "\r\n:"):
            raise ValueError("API header names are invalid.")
        if any(char in header_value for char in "\r\n"):
            raise ValueError("API header values cannot contain newlines.")
        if name.casefold() in forbidden:
            raise ValueError(
                f"Header '{name}' must be handled by authMode or the runtime."
            )
        result[name] = header_value
    return result


class ScriptModuleSaveRequest(ContractModel):
    id: str = Field(pattern=SCRIPT_ID_PATTERN, max_length=120)
    base_version: str | None = Field(default=None, pattern=SEMVER_PATTERN)
    summary: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    source: str = Field(min_length=1, max_length=120_000)


class ScriptModuleRuntimeView(ContractModel):
    id: str
    version: str
    title: str
    compiled_source: str


class ScriptModuleSummary(ContractModel):
    id: str
    version: str
    title: str
    description: str
    created_at: datetime


class ScriptModuleDetail(ScriptModuleRuntimeView):
    description: str
    source: str
    created_at: datetime


class ScriptCompileResult(ContractModel):
    valid: bool
    compiled_source: str | None = None
    issues: list[str] = Field(default_factory=list)


class ApiOperationSpec(ContractModel):
    id: str = Field(pattern=API_ID_PATTERN, max_length=120)
    version: str = Field(pattern=SEMVER_PATTERN)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    path: str = Field(min_length=1, max_length=500)
    auth_mode: Literal["none", "cookie", "bearer"] = "none"
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_ms: int = Field(default=15_000, ge=500, le=60_000)
    response_mode: Literal["json", "text"] = "json"

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        return _validate_api_path(value)

    @field_validator("headers")
    @classmethod
    def validate_headers(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_public_headers(value)


class ApiOperationSaveRequest(ContractModel):
    id: str = Field(pattern=API_ID_PATTERN, max_length=120)
    base_version: str | None = Field(default=None, pattern=SEMVER_PATTERN)
    summary: str = Field(min_length=1, max_length=240)
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    path: str = Field(min_length=1, max_length=500)
    auth_mode: Literal["none", "cookie", "bearer"] = "none"
    headers: dict[str, str] = Field(default_factory=dict)
    timeout_ms: int = Field(default=15_000, ge=500, le=60_000)
    response_mode: Literal["json", "text"] = "json"

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        return _validate_api_path(value)

    @field_validator("headers")
    @classmethod
    def validate_headers(cls, value: dict[str, str]) -> dict[str, str]:
        return _validate_public_headers(value)


class ApiOperationView(ApiOperationSpec):
    created_at: datetime


class IntegrationDeleteResult(ContractModel):
    id: str
    deleted: bool
    references: list[str] = Field(default_factory=list)


class ScriptGenerationRequest(ContractModel):
    instruction: str = Field(min_length=1, max_length=2000)
    module_id: str | None = Field(
        default=None,
        pattern=SCRIPT_ID_PATTERN,
    )
    base_version: str | None = Field(default=None, pattern=SEMVER_PATTERN)


class ApiOperationGenerationRequest(ContractModel):
    instruction: str = Field(min_length=1, max_length=2000)
    module_id: str | None = Field(
        default=None,
        pattern=API_ID_PATTERN,
    )
    base_version: str | None = Field(default=None, pattern=SEMVER_PATTERN)
