import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPk, pg_enum
from app.models.enums import Language, Role


class User(UUIDPk, Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (Index("uq_users_email_lower", text("lower(email)"), unique=True),)

    email: Mapped[str] = mapped_column(String(320))
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(pg_enum(Role, "user_role"), index=True)
    preferred_language: Mapped[Language] = mapped_column(
        pg_enum(Language, "language_code"), default=Language.EN
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    family_links: Mapped[list["ResidentFamilyLink"]] = relationship(back_populates="user")


class Resident(UUIDPk, Timestamps, Base):
    __tablename__ = "residents"

    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    date_of_birth: Mapped[date] = mapped_column(Date)
    preferred_language: Mapped[Language] = mapped_column(pg_enum(Language, "language_code"))
    service_area: Mapped[str] = mapped_column(String(100), index=True)
    mobility_notes: Mapped[str | None] = mapped_column(String(500))
    uses_wheelchair: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    family_links: Mapped[list["ResidentFamilyLink"]] = relationship(back_populates="resident")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class ResidentFamilyLink(UUIDPk, Timestamps, Base):
    __tablename__ = "resident_family_links"
    __table_args__ = (UniqueConstraint("resident_id", "user_id"),)

    resident_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("residents.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    relationship_label: Mapped[str] = mapped_column(String(50))  # what the user is to the resident
    # What the resident is to the user ("father", "mother", ...): lets "my father" resolve safely.
    resident_relationship: Mapped[str | None] = mapped_column(String(50))
    is_primary_contact: Mapped[bool] = mapped_column(Boolean, default=False)
    can_approve_changes: Mapped[bool] = mapped_column(Boolean, default=True)

    resident: Mapped[Resident] = relationship(back_populates="family_links")
    user: Mapped[User] = relationship(back_populates="family_links")


class Caregiver(UUIDPk, Timestamps, Base):
    __tablename__ = "caregivers"
    __table_args__ = (
        Index("ix_caregivers_languages", "languages", postgresql_using="gin"),
        Index("ix_caregivers_skills", "skills", postgresql_using="gin"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), unique=True
    )
    full_name: Mapped[str] = mapped_column(String(200))
    languages: Mapped[list[str]] = mapped_column(ARRAY(String(10)))
    skills: Mapped[list[str]] = mapped_column(ARRAY(String(50)))
    service_areas: Mapped[list[str]] = mapped_column(ARRAY(String(100)))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
