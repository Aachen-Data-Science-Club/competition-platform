from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from api.config import settings

connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(settings.DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass

def migrate_legacy_schema(engine):
    from sqlalchemy import inspect, text
    inspector = inspect(engine)
    if not inspector.has_table("competitions"):
        return

    with engine.begin() as connection:
        # Both Docker services can run this check against the same SQLite file.
        if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        columns = {column["name"] for column in inspect(connection).get_columns("competitions")}
        if "required_predictions" not in columns:
            if "classification_schema" in columns:
                connection.execute(text(
                    "ALTER TABLE competitions RENAME COLUMN classification_schema TO required_predictions"
                ))
            else:
                connection.execute(text(
                    "ALTER TABLE competitions ADD COLUMN required_predictions JSON NOT NULL DEFAULT '[]'"
                ))

        if "evaluation_days" not in columns:
            connection.execute(text(
                "ALTER TABLE competitions ADD COLUMN evaluation_days VARCHAR(512) DEFAULT ''"
            ))
        if "evaluation_datasets" not in columns:
            connection.execute(text(
                "ALTER TABLE competitions ADD COLUMN evaluation_datasets JSON DEFAULT '{}'"
            ))

        # seed.py can insert a Competition before the API runs Alembic.
        for column in ("submission_format", "submission_example"):
            if column not in columns:
                connection.execute(text(
                    f"ALTER TABLE competitions ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"
                ))

    if inspector.has_table("submissions"):
        sub_columns = {column["name"] for column in inspector.get_columns("submissions")}
        if "code_path" not in sub_columns:
            with engine.begin() as connection:
                connection.execute(text(
                    "ALTER TABLE submissions ADD COLUMN code_path VARCHAR(512) DEFAULT NULL"
                ))
