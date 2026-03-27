"""Insert two example projects into the portfolio database."""

from database import SessionLocal, engine, Base
from models import Project


def seed() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        examples = [
            Project(
                title="API Gateway Service",
                description="""## Overview

A **REST API gateway** that routes requests, applies rate limiting, and centralizes authentication for microservices.

## Stack highlights

- JWT validation at the edge
- Pluggable backends per route
- Structured logging for every request
""",
                tech_stack="Python, FastAPI, Redis, Docker",
                github_link="https://github.com/example/api-gateway",
                live_link="https://example.com",
                image_url=None,
                is_featured=True,
                display_order=1,
            ),
            Project(
                title="Personal Finance CLI",
                description="""## Overview

A small **command-line tool** to track expenses, categories, and monthly totals from the terminal.

## Features

- CSV import and export
- Simple SQLite storage
- Colored output for quick scans
""",
                tech_stack="Python, Click, SQLite, Rich",
                github_link="https://github.com/example/finance-cli",
                live_link=None,
                image_url=None,
                is_featured=False,
                display_order=2,
            ),
        ]

        added = 0
        for project in examples:
            exists = (
                db.query(Project).filter(Project.title == project.title).first()
            )
            if exists is None:
                db.add(project)
                added += 1

        db.commit()
        if added:
            print(f"Added {added} example project(s).")
        else:
            print("Example projects already present; nothing to add.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
