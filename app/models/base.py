'''Declarative base, shared audit columns and soft-delete helpers.'''

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, MetaData, Select, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Deterministic constraint names: the same names appear in the Alembic migration,
# so schema diffs stay readable and autogenerate never invents random suffixes.
NAMING_CONVENTION = {
    'ix': 'ix_%(table_name)s_%(column_0_N_name)s',
    'uq': 'uq_%(table_name)s_%(column_0_N_name)s',
    'ck': 'ck_%(table_name)s_%(constraint_name)s',
    'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
    'pk': 'pk_%(table_name)s',
}


class Base(DeclarativeBase):
    '''Declarative base carrying the project naming convention.'''

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class AuditMixin:
    '''Columns every business table of the platform must carry.

    id is a UUID primary key generated application side; org_id scopes the row to
    a tenant; site_id scopes it to a physical site (nullable, because a transcript
    may belong to the organisation as a whole); deleted_at is the soft-delete
    marker and is never used to physically delete rows.
    '''

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def soft_delete(self, at: datetime | None = None) -> None:
        self.deleted_at = at or datetime.now(timezone.utc)

    def restore(self) -> None:
        self.deleted_at = None

    @classmethod
    def active(cls) -> Select:
        '''Select only rows that have not been soft-deleted.'''

        return select(cls).where(cls.deleted_at.is_(None))
