from __future__ import annotations

from app.schemas.component import ComponentFilePatch
from app.schemas.page import ValidationIssue


def resolve_component_file_patches(
    files: list[ComponentFilePatch],
    base_files: dict[str, str] | None = None,
) -> tuple[list[ComponentFilePatch], list[ValidationIssue]]:
    base = dict(base_files or {})
    resolved: list[ComponentFilePatch] = []
    issues: list[ValidationIssue] = []

    for file_index, file in enumerate(files):
        path = f"files[{file_index}]"
        if file.content is not None:
            resolved.append(
                ComponentFilePatch(path=file.path, content=file.content)
            )
            continue
        if file.path not in base:
            issues.append(
                ValidationIssue(
                    code="component_edit_base_missing",
                    path=f"{path}.path",
                    message=(
                        f"无法编辑 {file.path}：该文件不在 "
                        "baseVersion 对应的组件版本中。"
                    ),
                )
            )
            continue
        content = base[file.path]
        failed = False
        for edit_index, edit in enumerate(file.edits):
            occurrences = content.count(edit.find)
            if occurrences == 0:
                issues.append(
                    ValidationIssue(
                        code="component_edit_not_found",
                        path=f"{path}.edits[{edit_index}].find",
                        message=(
                            f"{file.path} 中未找到要替换的文本："
                            f"{edit.find[:80]}"
                        ),
                    )
                )
                failed = True
                continue
            if occurrences > 1 and not edit.replace_all:
                issues.append(
                    ValidationIssue(
                        code="component_edit_ambiguous",
                        path=f"{path}.edits[{edit_index}].find",
                        message=(
                            f"{file.path} 中匹配到 {occurrences} 处相同文本；"
                            "请补充上下文或设置 replaceAll=true。"
                        ),
                    )
                )
                failed = True
                continue
            content = content.replace(
                edit.find,
                edit.replace,
                -1 if edit.replace_all else 1,
            )
        if not failed:
            resolved.append(
                ComponentFilePatch(path=file.path, content=content)
            )
    return resolved, issues


def base_file_contents(detail: dict | None) -> dict[str, str]:
    if not detail:
        return {}
    return {
        str(file["path"]): str(file["content"])
        for file in detail.get("files", [])
        if "path" in file and "content" in file
    }
