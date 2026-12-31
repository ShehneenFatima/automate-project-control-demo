"""Permanent storage for ProjectFlow entries.

Works with any SQLAlchemy database. On Streamlit Cloud, add a PostgreSQL URL
(for example from Neon or Supabase) to the app's secrets:

    [connections.projectflow_db]
    url = "postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require"

Without it, entries go to a local SQLite file (projectflow.db). That is fine on a
PC, but on Streamlit Cloud the file is wiped whenever the app restarts.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import streamlit as st
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine

LOCAL_DB = Path(__file__).parent / "projectflow.db"

metadata = MetaData()

# One row per entry: collection is e.g. "projects" or "boq", key is the entry's id,
# data is the entry as JSON.
records = Table(
    "projectflow_records",
    metadata,
    Column("collection", String(40), primary_key=True),
    Column("key", String(64), primary_key=True),
    Column("data", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# Uploaded files, kept apart so entries load quickly.
attachments = Table(
    "projectflow_attachments",
    metadata,
    Column("id", String(32), primary_key=True),
    Column("name", Text, nullable=False),
    Column("mime", Text),
    Column("size", Integer),
    Column("data", LargeBinary, nullable=False),
    Column("uploaded_at", DateTime(timezone=True), nullable=False),
)


def _postgres_driver(url: str) -> str:
    """Accept the string exactly as PostgreSQL hosts give it (postgres:// or postgresql://)."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


def database_url() -> tuple[str, bool]:
    """(url, permanent). Permanent means a real database is configured."""
    try:
        return _postgres_driver(str(st.secrets["connections"]["projectflow_db"]["url"]).strip()), True
    except Exception:  # no secrets file, or no [connections.projectflow_db]
        pass
    url = os.environ.get("PROJECTFLOW_DATABASE_URL")
    if url:
        return _postgres_driver(url.strip()), True
    return f"sqlite:///{LOCAL_DB.as_posix()}", False


@st.cache_resource(show_spinner=False)
def _engine(url: str) -> Engine:
    engine = create_engine(url, pool_pre_ping=True)
    metadata.create_all(engine)
    return engine


def engine() -> Engine:
    return _engine(database_url()[0])


def is_permanent() -> bool:
    return database_url()[1]


def load_rows() -> list[tuple[str, str, str]]:
    with engine().connect() as conn:
        result = conn.execute(
            select(records.c.collection, records.c.key, records.c.data).order_by(
                records.c.created_at, records.c.key
            )
        )
        return [tuple(row) for row in result]


def save_rows(changed: dict[tuple[str, str], str], removed: set[tuple[str, str]]) -> None:
    now = datetime.now(timezone.utc)
    with engine().begin() as conn:
        for offset, ((collection, key), data) in enumerate(changed.items()):
            where = (records.c.collection == collection) & (records.c.key == key)
            result = conn.execute(update(records).where(where).values(data=data, updated_at=now))
            if result.rowcount == 0:
                # A tiny offset keeps entries added together in the order they were added.
                created = now + timedelta(microseconds=offset)
                conn.execute(
                    insert(records).values(
                        collection=collection, key=key, data=data, created_at=created, updated_at=now
                    )
                )
        for collection, key in removed:
            conn.execute(delete(records).where((records.c.collection == collection) & (records.c.key == key)))


def save_attachment(name: str, mime: str, size: int, data: bytes) -> str:
    attachment_id = uuid.uuid4().hex
    with engine().begin() as conn:
        conn.execute(
            insert(attachments).values(
                id=attachment_id,
                name=name,
                mime=mime,
                size=size,
                data=data,
                uploaded_at=datetime.now(timezone.utc),
            )
        )
    return attachment_id


def read_attachment(attachment_id: str, eng: Engine | None = None) -> bytes:
    with (eng or engine()).connect() as conn:
        data = conn.execute(select(attachments.c.data).where(attachments.c.id == attachment_id)).scalar()
    return bytes(data) if data is not None else b""


def delete_attachment(attachment_id: str) -> None:
    with engine().begin() as conn:
        conn.execute(delete(attachments).where(attachments.c.id == attachment_id))


def load_collection(collection: str) -> list[tuple[str, str]]:
    """(key, data) of every entry in one collection."""
    with engine().connect() as conn:
        result = conn.execute(select(records.c.key, records.c.data).where(records.c.collection == collection))
        return [tuple(row) for row in result]
