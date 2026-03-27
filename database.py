"""SQLite setup for persistent /app/portfolio.db storage."""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

# Forceer altijd de persistente DB-locatie in de container.
DATABASE_URL = "sqlite:////app/portfolio.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)

# Voor éénmalige blokken (bijv. startup seed): with SessionLocal() as db: ... sluit de sessie automatisch.
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def ensure_schema_migrations() -> None:
    """
    Voeg ontbrekende kolommen toe aan bestaande SQLite-tabellen.
    create_all() maakt geen nieuwe kolommen op bestaande DB's.
    """
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    if not insp.has_table("projects"):
        return
    columns = {c["name"] for c in insp.get_columns("projects")}
    if "extra_images" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE projects ADD COLUMN extra_images TEXT"))

