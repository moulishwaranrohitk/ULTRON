from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import db_url

engine = create_engine(db_url(), connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_connection, _record):
    # The operator loop thread writes while the API reads: WAL + busy timeout
    # avoids spurious "database is locked" errors.
    try:
        cur = dbapi_connection.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()
    except Exception:
        pass
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Columns added after first release. create_all() never alters an
# existing table, so Sir's existing ultron.db needs these added in
# place; each is nullable/defaulted so old rows stay valid.
_ADDED_COLUMNS = {
    "reminders": {
        "call_on_due": "BOOLEAN DEFAULT 0",
    },
    "operator_steps": {
        "duration_ms": "INTEGER",
        "planning_ms": "INTEGER",
        "narration": "TEXT DEFAULT ''",
    },
}


def _migrate_added_columns():
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in _ADDED_COLUMNS.items():
            if table not in existing_tables:
                continue
            have = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in have:
                    conn.execute(text(
                        f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def init_db():
    from . import models  # noqa: F401  (register tables)

    Base.metadata.create_all(bind=engine)
    _migrate_added_columns()
