"""SQLite database connection management."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from app.config import get_settings


def resolve_db_path(db_path: Path | str | None = None) -> str:
    """Resolve the target SQLite database path."""
    target = db_path if db_path is not None else get_settings().db_path
    return str(target)


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and safe concurrency pragmas."""
    resolved = resolve_db_path(db_path)
    is_memory = resolved == ":memory:" or resolved.startswith("file::memory:")

    if not is_memory:
        Path(resolved).parent.mkdir(parents=True, exist_ok=True)

    # Use explicit BEGIN/COMMIT/ROLLBACK blocks rather than sqlite3's implicit DML transactions.
    conn = sqlite3.connect(resolved, timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    if not is_memory:
        conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def transaction(
    conn: sqlite3.Connection, *, immediate: bool = False
) -> Iterator[sqlite3.Connection]:
    """Run statements inside an explicit SQLite transaction."""
    conn.execute("BEGIN IMMEDIATE;" if immediate else "BEGIN;")
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    else:
        if conn.in_transaction:
            conn.execute("COMMIT;")


@contextmanager
def db_session(
    db_path: Path | str | None = None, *, write: bool = False
) -> Iterator[sqlite3.Connection]:
    """Yield a managed SQLite connection, wrapped in a write transaction when requested."""
    conn = get_connection(db_path)
    try:
        if write:
            with transaction(conn, immediate=True):
                yield conn
        else:
            yield conn
    finally:
        conn.close()
