"""Typed ORM views for membership and access policy. DDL lives in Alembic."""

from uuid import UUID

from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Membership(Base):
    __tablename__ = "organization_memberships"
    org: Mapped[UUID] = mapped_column(primary_key=True)
    uid: Mapped[UUID] = mapped_column(primary_key=True)
    role: Mapped[str]
    active: Mapped[bool]
    restricted: Mapped[bool]
