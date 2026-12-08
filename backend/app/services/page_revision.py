from __future__ import annotations

import hashlib
import json

from app.schemas.page import PageDocument


def page_revision(page: PageDocument) -> str:
    canonical = json.dumps(
        page.model_dump(by_alias=True, exclude_none=True),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"
