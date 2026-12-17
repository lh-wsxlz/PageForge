from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select

from app.database import (
    AgentCheckpointRecord,
    AgentRunRecord,
    ComponentFileRecord,
    ComponentVersionRecord,
    Database,
    DesignTokenRecord,
    IntegrationModuleRecord,
    PageRecord,
    PageVersionRecord,
    PresetAssetRecord,
    ProjectRecord,
)
from app.schemas.integration import (
    ApiOperationSpec,
    ApiOperationView,
    ScriptModuleDetail,
    ScriptModuleRuntimeView,
    ScriptModuleSummary,
)
from app.schemas.page import PageDocument
from app.schemas.workspace import (
    ComponentPresetAsset,
    ComponentVersionItem,
    DEFAULT_PROJECT_ID,
    DesignTokenAsset,
    PageSaveResult,
    PageVersionItem,
    PresetAssetSnapshot,
)
from app.services.page_revision import page_revision
from app.services.integration_references import (
    collect_page_integration_refs,
)


class WorkspaceRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def ensure_default_workspace(
        self,
        example_page: dict[str, Any],
    ) -> PageRecord:
        page = PageDocument.model_validate(example_page)
        with self._database.sessions() as session:
            project = session.get(ProjectRecord, DEFAULT_PROJECT_ID)
            if project is None:
                project = ProjectRecord(
                    id=DEFAULT_PROJECT_ID,
                    name="PageForge 项目",
                )
                session.add(project)

            record = session.get(PageRecord, page.id)
            if record is None:
                page_data = _dump_page(page)
                revision = page_revision(page)
                record = PageRecord(
                    id=page.id,
                    project_id=DEFAULT_PROJECT_ID,
                    name=page.name,
                    revision=revision,
                    version=1,
                    document=page_data,
                )
                session.add(record)
                session.add(
                    PageVersionRecord(
                        page_id=page.id,
                        version=1,
                        revision=revision,
                        document=page_data,
                        label="初始页面",
                    )
                )
            session.commit()
            return record

    def get_page(self, page_id: str) -> PageDocument | None:
        with self._database.sessions() as session:
            record = session.get(PageRecord, page_id)
            return (
                PageDocument.model_validate(record.document)
                if record
                else None
            )

    def save_page(
        self,
        page: PageDocument,
        label: str = "保存页面",
        create_version: bool = True,
    ) -> PageSaveResult:
        page_data = _dump_page(page)
        revision = page_revision(page)
        with self._database.sessions() as session:
            project = session.get(ProjectRecord, DEFAULT_PROJECT_ID)
            if project is None:
                session.add(
                    ProjectRecord(
                        id=DEFAULT_PROJECT_ID,
                        name="PageForge 项目",
                    )
                )

            record = session.get(PageRecord, page.id)
            created_version = False
            if record is None:
                version = 1
                record = PageRecord(
                    id=page.id,
                    project_id=DEFAULT_PROJECT_ID,
                    name=page.name,
                    revision=revision,
                    version=version,
                    document=page_data,
                )
                session.add(record)
                created_version = create_version
            elif record.revision != revision:
                version = record.version + 1 if create_version else record.version
                record.name = page.name
                record.revision = revision
                record.version = version
                record.document = page_data
                created_version = create_version
            else:
                version = record.version

            if created_version:
                session.add(
                    PageVersionRecord(
                        page_id=page.id,
                        version=version,
                        revision=revision,
                        document=page_data,
                        label=label,
                    )
                )
            session.commit()
            return PageSaveResult(
                page_id=page.id,
                revision=revision,
                version=version,
                created_version=created_version,
            )

    def save_page_if_revision(
        self,
        page: PageDocument,
        expected_revision: str,
        label: str,
    ) -> PageSaveResult | None:
        revision = page_revision(page)
        page_data = _dump_page(page)
        with self._database.sessions() as session:
            record = session.scalar(
                select(PageRecord)
                .where(PageRecord.id == page.id)
                .with_for_update()
            )
            if record is None or record.revision != expected_revision:
                return None
            version = record.version + 1
            record.name = page.name
            record.revision = revision
            record.version = version
            record.document = page_data
            session.add(
                PageVersionRecord(
                    page_id=page.id,
                    version=version,
                    revision=revision,
                    document=page_data,
                    label=label,
                )
            )
            session.commit()
            return PageSaveResult(
                page_id=page.id,
                revision=revision,
                version=version,
                created_version=True,
            )

    def list_versions(
        self,
        page_id: str,
        limit: int = 50,
    ) -> list[PageVersionItem]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(PageVersionRecord)
                .where(PageVersionRecord.page_id == page_id)
                .order_by(PageVersionRecord.version.desc())
                .limit(max(1, min(limit, 200)))
            ).all()
            return [
                PageVersionItem(
                    id=item.id,
                    version=item.version,
                    revision=item.revision,
                    label=item.label,
                    created_at=item.created_at,
                )
                for item in records
            ]

    def rollback_page(
        self,
        page_id: str,
        version_id: int,
    ) -> tuple[PageDocument, PageSaveResult] | None:
        with self._database.sessions() as session:
            version = session.get(PageVersionRecord, version_id)
            if version is None or version.page_id != page_id:
                return None
            page = PageDocument.model_validate(version.document)
            label = f"回滚到版本 {version.version}"
        result = self.save_page(page, label=label)
        return page, result

    def workspace(
        self,
        page_id: str,
    ) -> tuple[
        PageRecord,
        PresetAssetSnapshot,
        list[DesignTokenAsset],
    ]:
        with self._database.sessions() as session:
            page = session.get(PageRecord, page_id)
            if page is None:
                raise KeyError(page_id)
            presets = session.scalars(
                select(PresetAssetRecord).order_by(
                    PresetAssetRecord.preset_id
                )
            ).all()
            tokens = session.scalars(
                select(DesignTokenRecord).order_by(DesignTokenRecord.token_id)
            ).all()
            snapshot = PresetAssetSnapshot(
                custom_presets=[
                    ComponentPresetAsset.model_validate(item.definition)
                    for item in presets
                    if not item.hidden and item.definition is not None
                ],
                hidden_preset_ids=[
                    item.preset_id for item in presets if item.hidden
                ],
            )
            token_items = [
                DesignTokenAsset(
                    id=item.token_id,
                    label=item.label,
                    category=item.category,
                    value=item.value,
                    version=item.version,
                )
                for item in tokens
            ]
            return page, snapshot, token_items

    def sync_presets(
        self,
        snapshot: PresetAssetSnapshot,
    ) -> PresetAssetSnapshot:
        with self._database.sessions() as session:
            session.execute(delete(PresetAssetRecord))
            for preset in snapshot.custom_presets:
                session.add(
                    PresetAssetRecord(
                        preset_id=preset.id,
                        version=preset.version,
                        component_id=preset.component_id,
                        definition=preset.model_dump(
                            mode="json",
                            by_alias=True,
                            exclude_none=True,
                        ),
                        hidden=False,
                    )
                )
            for preset_id in snapshot.hidden_preset_ids:
                session.add(
                    PresetAssetRecord(
                        preset_id=preset_id,
                        version="1.0.0",
                        component_id="",
                        definition=None,
                        hidden=True,
                    )
                )
            session.commit()
        return snapshot

    def sync_tokens(
        self,
        tokens: list[DesignTokenAsset],
    ) -> list[DesignTokenAsset]:
        with self._database.sessions() as session:
            session.execute(delete(DesignTokenRecord))
            for token in tokens:
                session.add(
                    DesignTokenRecord(
                        token_id=token.id,
                        label=token.label,
                        category=token.category,
                        value=token.value,
                        version=token.version,
                    )
                )
            session.commit()
        return tokens

    def save_component_version(
        self,
        component_id: str,
        version: str,
        manifest: dict[str, Any],
        source_code: str | None = None,
        compiled: bool = False,
        files: list[dict[str, str]] | None = None,
    ) -> ComponentVersionItem:
        with self._database.sessions() as session:
            record = session.scalar(
                select(ComponentVersionRecord).where(
                    ComponentVersionRecord.component_id == component_id,
                    ComponentVersionRecord.version == version,
                )
            )
            if record is None:
                record = ComponentVersionRecord(
                    component_id=component_id,
                    version=version,
                    manifest=manifest,
                    source_code=source_code,
                    compiled=compiled,
                )
                session.add(record)
            else:
                record.manifest = manifest
                record.source_code = source_code
                record.compiled = compiled
                record.archived = False
            session.flush()
            if files is not None:
                session.execute(
                    delete(ComponentFileRecord).where(
                        ComponentFileRecord.component_id == component_id,
                        ComponentFileRecord.version == version,
                    )
                )
                for file in files:
                    session.add(
                        ComponentFileRecord(
                            component_id=component_id,
                            version=version,
                            path=file["path"],
                            content=file["content"],
                        )
                    )
            session.commit()
            session.refresh(record)
            return ComponentVersionItem(
                component_id=record.component_id,
                version=record.version,
                manifest=record.manifest,
                compiled=record.compiled,
                created_at=record.created_at,
            )

    def list_component_versions(
        self,
        *,
        include_archived: bool = False,
    ) -> list[ComponentVersionItem]:
        with self._database.sessions() as session:
            statement = select(ComponentVersionRecord)
            if not include_archived:
                statement = statement.where(
                    ComponentVersionRecord.archived.is_(False)
                )
            records = session.scalars(
                statement.order_by(
                    ComponentVersionRecord.component_id,
                    ComponentVersionRecord.id.desc(),
                )
            ).all()
            return [
                ComponentVersionItem(
                    component_id=item.component_id,
                    version=item.version,
                    manifest=item.manifest,
                    compiled=item.compiled,
                    created_at=item.created_at,
                )
                for item in records
            ]

    def list_component_versions_for(
        self,
        component_id: str,
    ) -> list[ComponentVersionItem]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(ComponentVersionRecord)
                .where(
                    ComponentVersionRecord.component_id == component_id
                )
                .order_by(ComponentVersionRecord.id.desc())
            ).all()
            return [
                ComponentVersionItem(
                    component_id=item.component_id,
                    version=item.version,
                    manifest=item.manifest,
                    compiled=item.compiled,
                    created_at=item.created_at,
                )
                for item in records
            ]

    def latest_components(self) -> list[ComponentVersionItem]:
        versions = self.list_component_versions()
        seen: set[str] = set()
        result: list[ComponentVersionItem] = []
        for item in versions:
            if item.component_id not in seen:
                seen.add(item.component_id)
                result.append(item)
        return result

    def get_component_version(
        self,
        component_id: str,
        version: str,
        *,
        include_archived: bool = True,
    ) -> ComponentVersionItem | None:
        with self._database.sessions() as session:
            statement = select(ComponentVersionRecord).where(
                ComponentVersionRecord.component_id == component_id,
                ComponentVersionRecord.version == version,
            )
            if not include_archived:
                statement = statement.where(
                    ComponentVersionRecord.archived.is_(False)
                )
            record = session.scalar(statement)
            if record is None:
                return None
            return ComponentVersionItem(
                component_id=record.component_id,
                version=record.version,
                manifest=record.manifest,
                compiled=record.compiled,
                created_at=record.created_at,
            )

    def component_files(
        self,
        component_id: str,
        version: str,
    ) -> list[dict[str, str]]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(ComponentFileRecord)
                .where(
                    ComponentFileRecord.component_id == component_id,
                    ComponentFileRecord.version == version,
                )
                .order_by(ComponentFileRecord.path)
            ).all()
            return [
                {"path": item.path, "content": item.content}
                for item in records
            ]

    def delete_component(self, component_id: str) -> bool:
        with self._database.sessions() as session:
            versions = session.scalars(
                select(ComponentVersionRecord).where(
                    ComponentVersionRecord.component_id == component_id
                )
            ).all()
            if not versions:
                return False
            # Component nodes pin an exact version. Archiving keeps existing
            # pages, page history and exports reproducible while removing the
            # component from the editable catalog.
            for record in versions:
                record.archived = True
            session.commit()
            return True

    def latest_script_modules(self) -> list[ScriptModuleDetail]:
        return self._latest_integration_modules("script", _script_detail)

    def script_module_versions(
        self,
        script_id: str,
    ) -> list[ScriptModuleDetail]:
        return self._integration_versions(
            "script",
            script_id,
            _script_detail,
        )

    def get_script_module(
        self,
        script_id: str,
        version: str,
    ) -> ScriptModuleDetail | None:
        record = self._get_integration_record("script", script_id, version)
        return _script_detail(record) if record is not None else None

    def list_script_runtime_views(self) -> list[ScriptModuleRuntimeView]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(IntegrationModuleRecord)
                .where(IntegrationModuleRecord.kind == "script")
                .order_by(
                    IntegrationModuleRecord.module_id,
                    IntegrationModuleRecord.id.desc(),
                )
            ).all()
            return [
                ScriptModuleRuntimeView(
                    id=record.module_id,
                    version=record.version,
                    title=record.title,
                    compiled_source=record.compiled_source or "",
                )
                for record in records
            ]

    def save_script_module_version(
        self,
        *,
        script_id: str,
        version: str,
        summary: str,
        title: str,
        description: str,
        source: str,
        compiled_source: str,
    ) -> ScriptModuleDetail:
        record = self._insert_integration_version(
            module_id=script_id,
            kind="script",
            version=version,
            title=title,
            description=description,
            definition={"summary": summary},
            source=source,
            compiled_source=compiled_source,
        )
        return _script_detail(record)

    def latest_api_operations(self) -> list[ApiOperationView]:
        return self._latest_integration_modules("api", _api_operation_view)

    def api_operation_versions(
        self,
        operation_id: str,
    ) -> list[ApiOperationView]:
        return self._integration_versions(
            "api",
            operation_id,
            _api_operation_view,
        )

    def get_api_operation(
        self,
        operation_id: str,
        version: str,
    ) -> ApiOperationView | None:
        record = self._get_integration_record(
            "api",
            operation_id,
            version,
        )
        return _api_operation_view(record) if record is not None else None

    def list_api_operation_views(self) -> list[ApiOperationView]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(IntegrationModuleRecord)
                .where(IntegrationModuleRecord.kind == "api")
                .order_by(
                    IntegrationModuleRecord.module_id,
                    IntegrationModuleRecord.id.desc(),
                )
            ).all()
            return [_api_operation_view(record) for record in records]

    def save_api_operation_version(
        self,
        *,
        operation_id: str,
        version: str,
        summary: str,
        definition: dict[str, Any],
    ) -> ApiOperationView:
        record = self._insert_integration_version(
            module_id=operation_id,
            kind="api",
            version=version,
            title=str(definition["title"]),
            description=str(definition.get("description", "")),
            definition={**definition, "summary": summary},
            source=None,
            compiled_source=None,
        )
        return _api_operation_view(record)

    def integration_reference_count(
        self,
        module_id: str,
        version: str | None = None,
    ) -> list[str]:
        references: list[str] = []
        with self._database.sessions() as session:
            pages = session.scalars(select(PageRecord)).all()
            versions = session.scalars(select(PageVersionRecord)).all()
            for page in pages:
                references.extend(
                    _matching_references(
                        page.id,
                        page.document,
                        module_id,
                        version,
                    )
                )
            for item in versions:
                references.extend(
                    _matching_references(
                        f"{item.page_id}@v{item.version}",
                        item.document,
                        module_id,
                        version,
                    )
                )
        return sorted(set(references))

    def delete_integration_module(
        self,
        module_id: str,
        kind: str,
    ) -> tuple[bool, list[str]]:
        references = self.integration_reference_count(module_id)
        if references:
            return False, references
        with self._database.sessions() as session:
            records = session.scalars(
                select(IntegrationModuleRecord).where(
                    IntegrationModuleRecord.module_id == module_id
                )
            ).all()
            if not records:
                return False, []
            if any(record.kind != kind for record in records):
                return False, []
            if all(record.archived for record in records):
                return False, []
            for record in records:
                record.archived = True
            session.commit()
            return True, []

    def _insert_integration_version(
        self,
        *,
        module_id: str,
        kind: str,
        version: str,
        title: str,
        description: str,
        definition: dict[str, Any],
        source: str | None,
        compiled_source: str | None,
    ) -> IntegrationModuleRecord:
        with self._database.sessions() as session:
            record = IntegrationModuleRecord(
                module_id=module_id,
                kind=kind,
                version=version,
                title=title,
                description=description,
                definition=definition,
                source=source,
                compiled_source=compiled_source,
            )
            session.add(record)
            session.commit()
            session.refresh(record)
            return record

    def _get_integration_record(
        self,
        kind: str,
        module_id: str,
        version: str,
    ) -> IntegrationModuleRecord | None:
        with self._database.sessions() as session:
            return session.scalar(
                select(IntegrationModuleRecord).where(
                    IntegrationModuleRecord.kind == kind,
                    IntegrationModuleRecord.module_id == module_id,
                    IntegrationModuleRecord.version == version,
                )
            )

    def _latest_integration_modules(
        self,
        kind: str,
        mapper: Any,
    ) -> list[Any]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(IntegrationModuleRecord)
                .where(
                    IntegrationModuleRecord.kind == kind,
                    IntegrationModuleRecord.archived.is_(False),
                )
                .order_by(
                    IntegrationModuleRecord.module_id,
                    IntegrationModuleRecord.id.desc(),
                )
            ).all()
            latest: dict[str, IntegrationModuleRecord] = {}
            for record in records:
                latest.setdefault(record.module_id, record)
            return [
                mapper(latest[module_id])
                for module_id in sorted(latest)
            ]

    def _integration_versions(
        self,
        kind: str,
        module_id: str,
        mapper: Any,
    ) -> list[Any]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(IntegrationModuleRecord)
                .where(
                    IntegrationModuleRecord.kind == kind,
                    IntegrationModuleRecord.module_id == module_id,
                )
                .order_by(IntegrationModuleRecord.id.desc())
            ).all()
            return [mapper(record) for record in records]

    def save_run(
        self,
        run_id: str,
        page_id: str | None,
        instruction: str,
        status: str,
        request: dict[str, Any],
        result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        with self._database.sessions() as session:
            record = session.get(AgentRunRecord, run_id)
            if record is None:
                record = AgentRunRecord(
                    id=run_id,
                    page_id=page_id,
                    instruction=instruction,
                    status=status,
                    request=request,
                    result=result,
                    error=error,
                )
                session.add(record)
            else:
                record.status = status
                record.result = result
                record.error = error
            session.commit()

    def save_run_checkpoint(
        self,
        run_id: str,
        version: int,
        status: str,
        state: dict[str, Any],
    ) -> None:
        with self._database.sessions() as session:
            record = session.get(AgentCheckpointRecord, run_id)
            if record is None:
                record = AgentCheckpointRecord(
                    run_id=run_id,
                    version=version,
                    status=status,
                    state=state,
                )
                session.add(record)
            else:
                record.version = version
                record.status = status
                record.state = state
            session.commit()

    def get_run_checkpoint(
        self,
        run_id: str,
    ) -> dict[str, Any] | None:
        with self._database.sessions() as session:
            record = session.get(AgentCheckpointRecord, run_id)
            if record is None:
                return None
            return {
                "run_id": record.run_id,
                "version": record.version,
                "status": record.status,
                "state": record.state,
                "updated_at": record.updated_at.isoformat(),
            }

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._database.sessions() as session:
            record = session.get(AgentRunRecord, run_id)
            if record is None:
                return None
            return {
                "id": record.id,
                "page_id": record.page_id,
                "instruction": record.instruction,
                "status": record.status,
                "request": record.request,
                "result": record.result,
                "error": record.error,
                "created_at": record.created_at.isoformat(),
                "updated_at": record.updated_at.isoformat(),
            }

    def list_runs(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(AgentRunRecord)
                .order_by(AgentRunRecord.created_at.desc())
                .limit(max(1, min(limit, 100)))
            ).all()
            return [
                {
                    "id": item.id,
                    "page_id": item.page_id,
                    "instruction": item.instruction,
                    "status": item.status,
                    "result": item.result,
                    "error": item.error,
                    "created_at": item.created_at.isoformat(),
                    "updated_at": item.updated_at.isoformat(),
                }
                for item in records
            ]


def _dump_page(page: PageDocument) -> dict[str, Any]:
    return page.model_dump(
        mode="json",
        by_alias=True,
        exclude_none=True,
    )


def _script_detail(
    record: IntegrationModuleRecord,
) -> ScriptModuleDetail:
    return ScriptModuleDetail(
        id=record.module_id,
        version=record.version,
        title=record.title,
        description=record.description,
        source=record.source or "",
        compiled_source=record.compiled_source or "",
        created_at=record.created_at,
    )


def _api_operation_view(
    record: IntegrationModuleRecord,
) -> ApiOperationView:
    payload = {
        key: value
        for key, value in record.definition.items()
        if key != "summary"
    }
    return ApiOperationView.model_validate(
        {
            **payload,
            "created_at": record.created_at,
        }
    )


def _matching_references(
    label: str,
    document: dict[str, Any],
    module_id: str,
    version: str | None,
) -> list[str]:
    scripts, api_operations = collect_page_integration_refs(document)
    result = [
        f"script:{item_id}@{item_version} in {label}"
        for item_id, item_version in scripts
        if item_id == module_id
        and (version is None or item_version == version)
    ]
    result.extend(
        f"api:{item_id}@{item_version} in {label}"
        for item_id, item_version in api_operations
        if item_id == module_id
        and (version is None or item_version == version)
    )
    return result
