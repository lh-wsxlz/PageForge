from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Engine,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    inspect,
    text,
)
from sqlalchemy.engine import make_url
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    sessionmaker,
)
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.pool import StaticPool


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class ProjectRecord(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class PageRecord(Base):
    __tablename__ = "pages"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    revision: Mapped[str] = mapped_column(String(71), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    document: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class PageVersionRecord(Base):
    __tablename__ = "page_versions"
    __table_args__ = (
        UniqueConstraint(
            "page_id",
            "version",
            name="uq_page_version",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    page_id: Mapped[str] = mapped_column(
        ForeignKey("pages.id"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[str] = mapped_column(String(71), nullable=False)
    document: Mapped[dict] = mapped_column(JSON, nullable=False)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )


class ComponentVersionRecord(Base):
    __tablename__ = "component_versions"
    __table_args__ = (
        UniqueConstraint(
            "component_id",
            "version",
            name="uq_component_version",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    component_id: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    manifest: Mapped[dict] = mapped_column(JSON, nullable=False)
    source_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    compiled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    archived: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )


class ComponentFileRecord(Base):
    __tablename__ = "component_files"
    __table_args__ = (
        UniqueConstraint(
            "component_id",
            "version",
            "path",
            name="uq_component_file",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    component_id: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    path: Mapped[str] = mapped_column(String(240), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)


class PresetAssetRecord(Base):
    __tablename__ = "component_presets"

    preset_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    component_id: Mapped[str] = mapped_column(String(120), nullable=False)
    definition: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    hidden: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class DesignTokenRecord(Base):
    __tablename__ = "design_tokens"

    token_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    value: Mapped[str] = mapped_column(String(300), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class ReusableModuleRecord(Base):
    __tablename__ = "reusable_modules"
    __table_args__ = (
        UniqueConstraint(
            "module_id",
            "version",
            name="uq_reusable_module_version",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    module_id: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        index=True,
    )
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    definition: Mapped[dict] = mapped_column(JSON, nullable=False)
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    node_count: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    source_page_id: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )
    source_run_id: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
    )
    usage_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class IntegrationModuleRecord(Base):
    __tablename__ = "integration_module_versions"
    __table_args__ = (
        UniqueConstraint(
            "module_id",
            "version",
            name="uq_integration_module_version",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    module_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    definition: Mapped[dict] = mapped_column(JSON, nullable=False)
    source: Mapped[str | None] = mapped_column(
        Text().with_variant(LONGTEXT(), "mysql"),
        nullable=True,
    )
    compiled_source: Mapped[str | None] = mapped_column(
        Text().with_variant(LONGTEXT(), "mysql"),
        nullable=True,
    )
    archived: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )


class AgentRunRecord(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    page_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    instruction: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    request: Mapped[dict] = mapped_column(JSON, nullable=False)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class AgentConversationRecord(Base):
    __tablename__ = "agent_conversations"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    page_id: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class AgentMessageRecord(Base):
    __tablename__ = "agent_conversation_messages"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )
    conversation_id: Mapped[str] = mapped_column(
        String(80),
        ForeignKey("agent_conversations.id"),
        nullable=False,
        index=True,
    )
    run_id: Mapped[str | None] = mapped_column(
        String(80),
        nullable=True,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )


class AgentCheckpointRecord(Base):
    __tablename__ = "agent_run_checkpoints"

    run_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    state: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class AgentAuditRecord(Base):
    __tablename__ = "agent_audit_events"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "sequence",
            name="uq_agent_audit_sequence",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    stage: Mapped[str | None] = mapped_column(String(80), nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )


class AgentEvaluationReportRecord(Base):
    __tablename__ = "agent_evaluation_reports"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    mode: Mapped[str] = mapped_column(String(40), nullable=False)
    report: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )


class MemoryRecord(Base):
    __tablename__ = "memories"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "fingerprint",
            name="uq_project_memory_fingerprint",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(
        String(20),
        default="user",
        nullable=False,
    )
    pinned: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    importance: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    hits: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
    )


_COLUMN_MIGRATIONS: tuple[
    tuple[int, str, str, str, str],
    ...,
] = (
    (
        1,
        "integration_module_versions.archived",
        "integration_module_versions",
        "archived",
        "BOOLEAN NOT NULL DEFAULT 0",
    ),
    (
        2,
        "component_versions.archived",
        "component_versions",
        "archived",
        "BOOLEAN NOT NULL DEFAULT 0",
    ),
    (
        3,
        "memories.source",
        "memories",
        "source",
        "VARCHAR(20) NOT NULL DEFAULT 'user'",
    ),
    (
        4,
        "memories.pinned",
        "memories",
        "pinned",
        "BOOLEAN NOT NULL DEFAULT 0",
    ),
)


def _apply_schema_migrations(engine: Engine) -> None:
    """Apply the small ordered schema migrations needed by existing databases.

    ``create_all`` creates missing tables but never evolves existing ones. The
    project already ships with SQLAlchemy and does not require Alembic, so this
    runner records each idempotent migration before the application serves
    requests. Fresh databases already contain these columns and are simply
    stamped as migrated.
    """

    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version INTEGER NOT NULL PRIMARY KEY, "
                "name VARCHAR(180) NOT NULL, "
                "applied_at DATETIME NOT NULL)"
            )
        )
        applied = {
            int(row[0])
            for row in connection.execute(
                text("SELECT version FROM schema_migrations")
            )
        }
        for version, name, table_name, column_name, column_ddl in (
            _COLUMN_MIGRATIONS
        ):
            if version in applied:
                continue
            inspector = inspect(connection)
            if inspector.has_table(table_name):
                columns = {
                    column["name"]
                    for column in inspector.get_columns(table_name)
                }
                if column_name not in columns:
                    quote = connection.dialect.identifier_preparer.quote
                    connection.execute(
                        text(
                            f"ALTER TABLE {quote(table_name)} "
                            f"ADD COLUMN {quote(column_name)} "
                            f"{column_ddl}"
                        )
                    )
            connection.execute(
                text(
                    "INSERT INTO schema_migrations "
                    "(version, name, applied_at) "
                    "VALUES (:version, :name, :applied_at)"
                ),
                {
                    "version": version,
                    "name": name,
                    "applied_at": utcnow(),
                },
            )


class Database:
    def __init__(self, url: str) -> None:
        parsed = make_url(url)
        connect_args: dict[str, object] = {}
        engine_args: dict[str, object] = {}
        is_sqlite = parsed.drivername.startswith("sqlite")
        if is_sqlite:
            connect_args["check_same_thread"] = False
            if not parsed.database or parsed.database == ":memory:":
                engine_args["poolclass"] = StaticPool
            else:
                database_path = Path(parsed.database)
                if not database_path.is_absolute():
                    database_path = Path.cwd() / database_path
                database_path.parent.mkdir(parents=True, exist_ok=True)

        self.engine: Engine = create_engine(
            url,
            connect_args=connect_args,
            pool_pre_ping=True,
            **engine_args,
        )
        Base.metadata.create_all(self.engine)
        _apply_schema_migrations(self.engine)
        self.sessions = sessionmaker(
            self.engine,
            expire_on_commit=False,
            class_=Session,
        )
