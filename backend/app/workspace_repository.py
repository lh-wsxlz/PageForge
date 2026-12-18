from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database import (
    AgentCheckpointRecord,
    AgentConversationRecord,
    AgentAuditRecord,
    AgentEvaluationReportRecord,
    AgentMessageRecord,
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
    ReusableModuleRecord,
    utcnow,
)
from app.schemas.integration import (
    ApiOperationSpec,
    ApiOperationView,
    ScriptModuleDetail,
    ScriptModuleRuntimeView,
    ScriptModuleSummary,
)
from app.schemas.changeset import (
    ApiResourceDraft,
    ChangeSetResourceDraft,
    ChangeSetTransactionResult,
    ComponentResourceDraft,
    PreparedChangeSetResource,
    ScriptResourceDraft,
)
from app.schemas.audit import AgentAuditEvent
from app.schemas.agent import AgentEvaluationReportView
from app.schemas.module import (
    ReusableModuleAsset,
    ReusableModuleCandidate,
    ReusableModuleSummary,
    ReusableModuleUpdateRequest,
)
from app.schemas.page import BehaviorSpec
from app.schemas.page import PageDocument, ValidationIssue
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

    def save_reusable_module(
        self,
        candidate: ReusableModuleCandidate,
        *,
        source_page_id: str | None = None,
        source_run_id: str | None = None,
    ) -> tuple[ReusableModuleAsset, bool]:
        definition = {
            "root": candidate.root.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            "behaviors": candidate.behaviors.model_dump(
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
        }
        with self._database.sessions() as session:
            record = session.scalar(
                select(ReusableModuleRecord).where(
                    ReusableModuleRecord.module_id == candidate.module_id,
                    ReusableModuleRecord.version == candidate.version,
                )
            )
            created = record is None
            if record is None:
                record = ReusableModuleRecord(
                    module_id=candidate.module_id,
                    version=candidate.version,
                    title=candidate.title,
                    description=candidate.description,
                    category=candidate.category,
                    tags=list(candidate.tags),
                    definition=definition,
                    enabled=True,
                    node_count=candidate.node_count,
                    estimated_tokens=candidate.estimated_tokens,
                    source_page_id=source_page_id,
                    source_run_id=source_run_id,
                    usage_count=0,
                )
                session.add(record)
            else:
                record.enabled = True
                if not record.source_page_id:
                    record.source_page_id = source_page_id
                if not record.source_run_id:
                    record.source_run_id = source_run_id
            session.commit()
            return _module_asset(record), created

    def list_reusable_modules(
        self,
        *,
        include_disabled: bool = False,
    ) -> list[ReusableModuleAsset]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(ReusableModuleRecord).order_by(
                    ReusableModuleRecord.module_id,
                    ReusableModuleRecord.id.desc(),
                )
            ).all()
        latest: dict[str, ReusableModuleRecord] = {}
        for record in records:
            latest.setdefault(record.module_id, record)
        return [
            _module_asset(record)
            for record in latest.values()
            if include_disabled or record.enabled
        ]

    def list_reusable_module_summaries(
        self,
        *,
        include_disabled: bool = False,
    ) -> list[ReusableModuleSummary]:
        return [
            ReusableModuleSummary(
                id=item.id,
                version=item.version,
                title=item.title,
                description=item.description,
                category=item.category,
                tags=item.tags,
                enabled=item.enabled,
                node_count=item.node_count,
                estimated_tokens=item.estimated_tokens,
                usage_count=item.usage_count,
                source_page_id=item.source_page_id,
                source_run_id=item.source_run_id,
                updated_at=item.updated_at,
            )
            for item in self.list_reusable_modules(
                include_disabled=include_disabled
            )
        ]

    def get_reusable_module(
        self,
        module_id: str,
        version: str | None = None,
        *,
        include_disabled: bool = False,
    ) -> ReusableModuleAsset | None:
        with self._database.sessions() as session:
            query = select(ReusableModuleRecord).where(
                ReusableModuleRecord.module_id == module_id
            )
            if version:
                query = query.where(
                    ReusableModuleRecord.version == version
                )
            query = query.order_by(ReusableModuleRecord.id.desc())
            records = session.scalars(query).all()
        record = next(
            (
                item
                for item in records
                if include_disabled or item.enabled
            ),
            None,
        )
        return _module_asset(record) if record else None

    def update_reusable_module(
        self,
        module_id: str,
        request: ReusableModuleUpdateRequest,
    ) -> ReusableModuleAsset | None:
        with self._database.sessions() as session:
            record = session.scalar(
                select(ReusableModuleRecord)
                .where(ReusableModuleRecord.module_id == module_id)
                .order_by(ReusableModuleRecord.id.desc())
            )
            if record is None:
                return None
            changes = request.model_dump(exclude_unset=True)
            if changes.get("title") is not None:
                record.title = str(changes["title"])
            if changes.get("description") is not None:
                record.description = str(changes["description"])
            if changes.get("tags") is not None:
                record.tags = list(changes["tags"])
            if changes.get("enabled") is not None:
                record.enabled = bool(changes["enabled"])
            session.commit()
            return _module_asset(record)

    def delete_reusable_module(self, module_id: str) -> bool:
        with self._database.sessions() as session:
            records = session.scalars(
                select(ReusableModuleRecord).where(
                    ReusableModuleRecord.module_id == module_id
                )
            ).all()
            if not records:
                return False
            for record in records:
                session.delete(record)
            session.commit()
            return True

    def increment_module_usage(
        self,
        module_versions: list[tuple[str, str]],
    ) -> None:
        if not module_versions:
            return
        with self._database.sessions() as session:
            for module_id, version in module_versions:
                record = session.scalar(
                    select(ReusableModuleRecord).where(
                        ReusableModuleRecord.module_id == module_id,
                        ReusableModuleRecord.version == version,
                    )
                )
                if record is not None:
                    record.usage_count += 1
            session.commit()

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

    def preview_change_set_versions(
        self,
        resources: list[PreparedChangeSetResource],
    ) -> tuple[dict[str, str], list[ValidationIssue]]:
        drafts = [item.draft for item in resources]
        with self._database.sessions() as session:
            return _plan_resource_versions(session, drafts)

    def apply_change_set(
        self,
        *,
        run_id: str,
        page: PageDocument,
        expected_revision: str,
        label: str,
        resources: list[PreparedChangeSetResource],
        finalize_page: Callable[
            [PageDocument, dict[str, str]],
            tuple[PageDocument | None, list[ValidationIssue]],
        ],
    ) -> ChangeSetTransactionResult:
        previous_revision = expected_revision
        with self._database.sessions() as session:
            page_record = session.scalar(
                select(PageRecord)
                .where(PageRecord.id == page.id)
                .with_for_update()
            )
            if (
                page_record is None
                or page_record.revision != expected_revision
            ):
                return ChangeSetTransactionResult(
                    applied=False,
                    previous_revision=previous_revision,
                    issues=[
                        ValidationIssue(
                            code="stale_page_revision",
                            path="pageRevision",
                            message=(
                                "页面已被其他操作修改，请重新生成 Agent 修改。"
                            ),
                        )
                    ],
                )

            versions, version_issues = _plan_resource_versions(
                session,
                [item.draft for item in resources],
            )
            if version_issues:
                return ChangeSetTransactionResult(
                    applied=False,
                    previous_revision=previous_revision,
                    issues=version_issues,
                )

            final_page, final_issues = finalize_page(page, versions)
            if final_issues or final_page is None:
                return ChangeSetTransactionResult(
                    applied=False,
                    previous_revision=previous_revision,
                    issues=final_issues
                    or [
                        ValidationIssue(
                            code="changeset_finalize_failed",
                            path="page",
                            message="ChangeSet 最终页面生成失败。",
                        )
                    ],
                )

            for prepared in resources:
                draft = prepared.draft
                version = versions[draft.key]
                if isinstance(draft, ComponentResourceDraft):
                    manifest = draft.manifest_for_version(version)
                    session.add(
                        ComponentVersionRecord(
                            component_id=draft.id,
                            version=version,
                            manifest=manifest.model_dump(
                                mode="json",
                                by_alias=True,
                                exclude_none=True,
                            ),
                            source_code=next(
                                (
                                    item.content
                                    for item in draft.files
                                    if item.path == draft.entry_file
                                ),
                                None,
                            ),
                            compiled=True,
                            archived=False,
                        )
                    )
                    for item in draft.files:
                        session.add(
                            ComponentFileRecord(
                                component_id=draft.id,
                                version=version,
                                path=item.path,
                                content=item.content,
                            )
                        )
                elif isinstance(draft, ScriptResourceDraft):
                    session.add(
                        IntegrationModuleRecord(
                            module_id=draft.id,
                            kind="script",
                            version=version,
                            title=draft.title,
                            description=draft.description,
                            definition={"summary": draft.summary},
                            source=draft.source,
                            compiled_source=prepared.compiled_source or "",
                            archived=False,
                        )
                    )
                else:
                    definition = draft.model_dump(
                        mode="json",
                        by_alias=True,
                        exclude_none=True,
                        exclude={
                            "key",
                            "kind",
                            "mode",
                            "base_version",
                            "summary",
                        },
                    )
                    definition["version"] = version
                    definition["summary"] = draft.summary
                    session.add(
                        IntegrationModuleRecord(
                            module_id=draft.id,
                            kind="api",
                            version=version,
                            title=draft.title,
                            description=draft.description,
                            definition=definition,
                            source=None,
                            compiled_source=None,
                            archived=False,
                        )
                    )

            final_revision = page_revision(final_page)
            next_version = page_record.version + 1
            page_record.name = final_page.name
            page_record.revision = final_revision
            page_record.version = next_version
            page_record.document = _dump_page(final_page)
            session.add(
                PageVersionRecord(
                    page_id=final_page.id,
                    version=next_version,
                    revision=final_revision,
                    document=_dump_page(final_page),
                    label=label,
                )
            )

            run_record = session.get(AgentRunRecord, run_id)
            if run_record is not None:
                run_record.status = "applied"
                run_record.error = None
            session.commit()
            return ChangeSetTransactionResult(
                applied=True,
                previous_revision=previous_revision,
                revision=final_revision,
                page=final_page,
                resource_versions=versions,
            )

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

    def claim_run_resume(
        self,
        run_id: str,
        allowed_statuses: set[str],
    ) -> bool:
        with self._database.sessions() as session:
            record = session.scalar(
                select(AgentRunRecord)
                .where(AgentRunRecord.id == run_id)
                .with_for_update()
            )
            if (
                record is None
                or record.status not in allowed_statuses
            ):
                return False
            record.status = "running"
            record.result = None
            record.error = None
            session.commit()
            return True

    def update_run_apply_artifacts(
        self,
        run_id: str,
        *,
        reuse_candidates: list[dict[str, Any]],
        used_assets: list[dict[str, Any]],
    ) -> None:
        with self._database.sessions() as session:
            record = session.get(AgentRunRecord, run_id)
            if record is None or not isinstance(record.result, dict):
                return
            result = dict(record.result)
            result["reuseCandidates"] = reuse_candidates
            result["usedAssets"] = used_assets
            record.result = result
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

    def create_conversation(
        self,
        *,
        page_id: str | None = None,
        title: str = "新对话",
    ) -> dict[str, Any]:
        conversation_id = f"conv_{uuid4().hex}"
        normalized_title = title.strip()[:160] or "新对话"
        with self._database.sessions() as session:
            record = AgentConversationRecord(
                id=conversation_id,
                page_id=page_id,
                title=normalized_title,
            )
            session.add(record)
            session.commit()
            return {
                "id": record.id,
                "page_id": record.page_id,
                "title": record.title,
                "created_at": record.created_at.isoformat(),
                "updated_at": record.updated_at.isoformat(),
            }

    def list_conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(AgentConversationRecord)
                .order_by(AgentConversationRecord.updated_at.desc())
                .limit(max(1, min(limit, 100)))
            ).all()
            result: list[dict[str, Any]] = []
            for record in records:
                messages = session.scalars(
                    select(AgentMessageRecord)
                    .where(
                        AgentMessageRecord.conversation_id == record.id
                    )
                    .order_by(AgentMessageRecord.id.desc())
                    .limit(1)
                ).all()
                count = session.scalar(
                    select(func.count())
                    .select_from(AgentMessageRecord)
                    .where(
                        AgentMessageRecord.conversation_id == record.id
                    )
                )
                last_message = messages[0].content if messages else ""
                result.append(
                    {
                        "id": record.id,
                        "page_id": record.page_id,
                        "title": record.title,
                        "last_message": last_message[:180],
                        "message_count": int(count or 0),
                        "created_at": record.created_at.isoformat(),
                        "updated_at": record.updated_at.isoformat(),
                    }
                )
            return result

    def get_conversation(
        self,
        conversation_id: str,
    ) -> dict[str, Any] | None:
        with self._database.sessions() as session:
            record = session.get(AgentConversationRecord, conversation_id)
            if record is None:
                return None
            messages = session.scalars(
                select(AgentMessageRecord)
                .where(
                    AgentMessageRecord.conversation_id == conversation_id
                )
                .order_by(AgentMessageRecord.id.asc())
            ).all()
            return {
                "id": record.id,
                "page_id": record.page_id,
                "title": record.title,
                "created_at": record.created_at.isoformat(),
                "updated_at": record.updated_at.isoformat(),
                "messages": [
                    {
                        "id": item.id,
                        "conversation_id": item.conversation_id,
                        "role": item.role,
                        "content": item.content,
                        "status": item.status,
                        "run_id": item.run_id,
                        "created_at": item.created_at.isoformat(),
                    }
                    for item in messages
                ],
            }

    def rename_conversation(
        self,
        conversation_id: str,
        title: str,
    ) -> dict[str, Any] | None:
        normalized = title.strip()[:160]
        if not normalized:
            return None
        with self._database.sessions() as session:
            record = session.get(AgentConversationRecord, conversation_id)
            if record is None:
                return None
            record.title = normalized
            session.commit()
            return {
                "id": record.id,
                "page_id": record.page_id,
                "title": record.title,
                "created_at": record.created_at.isoformat(),
                "updated_at": record.updated_at.isoformat(),
            }

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._database.sessions() as session:
            record = session.get(AgentConversationRecord, conversation_id)
            if record is None:
                return False
            session.execute(
                delete(AgentMessageRecord).where(
                    AgentMessageRecord.conversation_id == conversation_id
                )
            )
            session.delete(record)
            session.commit()
            return True

    def append_conversation_message(
        self,
        conversation_id: str,
        *,
        role: str,
        content: str,
        run_id: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any] | None:
        normalized_content = content.strip()
        if not normalized_content:
            normalized_content = "（空）"
        with self._database.sessions() as session:
            conversation = session.get(
                AgentConversationRecord,
                conversation_id,
            )
            if conversation is None:
                return None
            message = None
            if run_id is not None:
                message = session.scalar(
                    select(AgentMessageRecord).where(
                        AgentMessageRecord.run_id == run_id,
                        AgentMessageRecord.role == role,
                    )
                )
            if message is None:
                message = AgentMessageRecord(
                    conversation_id=conversation_id,
                    run_id=run_id,
                    role=role,
                    content=normalized_content,
                    status=status,
                )
                session.add(message)
            else:
                message.content = normalized_content
                message.status = status
            conversation.updated_at = utcnow()
            session.commit()
            return {
                "id": message.id,
                "conversation_id": message.conversation_id,
                "role": message.role,
                "content": message.content,
                "status": message.status,
                "run_id": message.run_id,
                "created_at": message.created_at.isoformat(),
            }

    def update_run_message_status(self, run_id: str, status: str) -> None:
        with self._database.sessions() as session:
            messages = session.scalars(
                select(AgentMessageRecord).where(
                    AgentMessageRecord.run_id == run_id,
                    AgentMessageRecord.role == "assistant",
                )
            ).all()
            for message in messages:
                message.status = status
            session.commit()

    def set_conversation_title_if_default(
        self,
        conversation_id: str,
        instruction: str,
    ) -> None:
        title = " ".join(instruction.split())[:60]
        if not title:
            return
        with self._database.sessions() as session:
            record = session.get(AgentConversationRecord, conversation_id)
            if record is None or record.title != "新对话":
                return
            record.title = title
            session.commit()

    def append_audit_event(
        self,
        run_id: str,
        event: dict[str, Any],
    ) -> AgentAuditEvent:
        with self._database.sessions() as session:
            current = session.scalar(
                select(func.max(AgentAuditRecord.sequence)).where(
                    AgentAuditRecord.run_id == run_id
                )
            )
            record = AgentAuditRecord(
                run_id=run_id,
                sequence=int(current or 0) + 1,
                event_type=str(event.get("event_type", "event")),
                status=str(event.get("status", "completed")),
                stage=(
                    str(event["stage"])
                    if event.get("stage") is not None
                    else None
                ),
                task_id=(
                    str(event["task_id"])
                    if event.get("task_id") is not None
                    else None
                ),
                summary=str(event.get("summary", ""))[:2000],
                payload=dict(event.get("payload") or {}),
            )
            session.add(record)
            session.commit()
            session.refresh(record)
            return _audit_view(record)

    def list_audit_events(
        self,
        run_id: str,
        limit: int = 500,
    ) -> list[AgentAuditEvent]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(AgentAuditRecord)
                .where(AgentAuditRecord.run_id == run_id)
                .order_by(AgentAuditRecord.sequence.asc())
                .limit(max(1, min(limit, 2000)))
            ).all()
            return [_audit_view(item) for item in records]

    def save_evaluation_report(
        self,
        *,
        model: str,
        mode: str,
        report: dict[str, Any],
    ) -> AgentEvaluationReportView:
        record = AgentEvaluationReportRecord(
            id=f"eval_{uuid4().hex}",
            model=model,
            mode=mode,
            report=report,
        )
        with self._database.sessions() as session:
            session.add(record)
            session.commit()
            session.refresh(record)
            return _evaluation_view(record)

    def list_evaluation_reports(
        self,
        limit: int = 20,
    ) -> list[AgentEvaluationReportView]:
        with self._database.sessions() as session:
            records = session.scalars(
                select(AgentEvaluationReportRecord)
                .order_by(AgentEvaluationReportRecord.created_at.desc())
                .limit(max(1, min(limit, 100)))
            ).all()
            return [_evaluation_view(item) for item in records]


def _plan_resource_versions(
    session: Session,
    drafts: list[ChangeSetResourceDraft],
) -> tuple[dict[str, str], list[ValidationIssue]]:
    versions: dict[str, str] = {}
    issues: list[ValidationIssue] = []
    keys = [item.key for item in drafts]
    kinds = [item.kind for item in drafts]
    if len(keys) != len(set(keys)):
        issues.append(
            ValidationIssue(
                code="duplicate_resource_key",
                path="resourceDrafts",
                message="资源草稿 key 必须唯一。",
            )
        )
    if len(kinds) != len(set(kinds)):
        issues.append(
            ValidationIssue(
                code="duplicate_resource_kind",
                path="resourceDrafts",
                message="首版 ChangeSet 每种资源最多允许一个草稿。",
            )
        )

    for index, draft in enumerate(drafts):
        path = f"resourceDrafts[{index}]"
        if isinstance(draft, ComponentResourceDraft):
            records = session.scalars(
                select(ComponentVersionRecord)
                .where(ComponentVersionRecord.component_id == draft.id)
                .order_by(ComponentVersionRecord.id.desc())
                .with_for_update()
            ).all()
        else:
            kind = "script" if isinstance(draft, ScriptResourceDraft) else "api"
            records = session.scalars(
                select(IntegrationModuleRecord)
                .where(
                    IntegrationModuleRecord.module_id == draft.id,
                    IntegrationModuleRecord.kind == kind,
                )
                .order_by(IntegrationModuleRecord.id.desc())
                .with_for_update()
            ).all()

        if draft.mode == "create":
            if records:
                issues.append(
                    ValidationIssue(
                        code="resource_create_conflict",
                        path=path,
                        message=(
                            f"资源 {draft.kind} / {draft.id} 已存在，"
                            "不能按新建处理。"
                        ),
                    )
                )
            else:
                versions[draft.key] = "1.0.0"
            continue

        if not records:
            issues.append(
                ValidationIssue(
                    code="resource_not_found",
                    path=path,
                    message=(
                        f"待更新资源 {draft.kind} / {draft.id} 不存在。"
                    ),
                )
            )
            continue
        latest = records[0]
        if getattr(latest, "archived", False):
            issues.append(
                ValidationIssue(
                    code="resource_archived",
                    path=path,
                    message=(
                        f"资源 {draft.kind} / {draft.id} 已归档，"
                        "不能继续更新。"
                    ),
                )
            )
            continue
        if latest.version != draft.base_version:
            issues.append(
                ValidationIssue(
                    code="resource_version_conflict",
                    path=path,
                    message=(
                        f"资源 {draft.kind} / {draft.id} 的当前版本为 "
                        f"{latest.version}，ChangeSet 基于 "
                        f"{draft.base_version}。"
                    ),
                )
            )
            continue
        versions[draft.key] = _next_patch_version(latest.version)

    return versions, issues


def _next_patch_version(version: str) -> str:
    major, minor, patch = (int(part) for part in version.split("."))
    return f"{major}.{minor}.{patch + 1}"


def _audit_view(record: AgentAuditRecord) -> AgentAuditEvent:
    return AgentAuditEvent(
        id=record.id,
        run_id=record.run_id,
        sequence=record.sequence,
        event_type=record.event_type,
        status=record.status,
        stage=record.stage,
        task_id=record.task_id,
        summary=record.summary,
        payload=record.payload,
        created_at=record.created_at,
    )


def _evaluation_view(
    record: AgentEvaluationReportRecord,
) -> AgentEvaluationReportView:
    return AgentEvaluationReportView(
        id=record.id,
        model=record.model,
        mode=record.mode,
        report=record.report,
        created_at=record.created_at,
    )


def _module_asset(record: ReusableModuleRecord) -> ReusableModuleAsset:
    definition = record.definition or {}
    return ReusableModuleAsset(
        id=record.module_id,
        version=record.version,
        title=record.title,
        description=record.description,
        category=record.category,
        tags=list(record.tags or []),
        enabled=record.enabled,
        root=definition["root"],
        behaviors=BehaviorSpec.model_validate(
            definition.get("behaviors") or {}
        ),
        node_count=record.node_count,
        estimated_tokens=record.estimated_tokens,
        source_page_id=record.source_page_id,
        source_run_id=record.source_run_id,
        usage_count=record.usage_count,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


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
