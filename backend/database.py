import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite:///./asvrf.db",
)

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True if not DATABASE_URL.startswith("sqlite") else False,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def ensure_schema_columns(target_engine=None) -> None:
    """Safely adds newly introduced columns to existing SQLite/PostgreSQL tables without dropping data."""
    eng = target_engine or engine
    inspector = inspect(eng)
    existing_tables = set(inspector.get_table_names())

    migrations: dict[str, list[tuple[str, str]]] = {
        "storage_devices": [
            ("serial_number", "VARCHAR(128) DEFAULT 'Unknown'"),
            ("discovery_source", "VARCHAR(50) DEFAULT 'mock'"),
            ("metadata_completeness", "FLOAT DEFAULT 1.0"),
            ("capabilities_json", "TEXT"),
        ],
        "device_fingerprints": [
            ("recognition_status", "VARCHAR(50) DEFAULT 'RECOGNIZED'"),
            ("metadata_completeness", "FLOAT DEFAULT 1.0"),
            ("calibrated", "BOOLEAN DEFAULT 1"),
            ("probabilities_json", "TEXT"),
        ],
    }

    with eng.begin() as conn:
        for table_name, cols in migrations.items():
            if table_name not in existing_tables:
                continue
            current_cols = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_ddl in cols:
                if col_name not in current_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
