"""Schema version marker used to detect databases created by an older LendR."""

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

SCHEMA_VERSION = 4


class SchemaMeta(Base):
    __tablename__ = "lendr_schema"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
