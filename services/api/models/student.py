from __future__ import annotations

from uuid import UUID

from sqlalchemy import ForeignKey, SmallInteger, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class Student(Base):
    __tablename__ = "students"

    # Primary key that is also a foreign key: one student profile per user (1:1).
    user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # The Student ID the user types at login (see problem P2).
    student_code: Mapped[str] = mapped_column(
        String(20),
        unique=True,
        nullable=False,
    )
    faculty: Mapped[str | None] = mapped_column(String(100), nullable=True)
    academic_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
