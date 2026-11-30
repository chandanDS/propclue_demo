"""Create the least-privilege PostgreSQL role used by the Streamlit source reader."""
from __future__ import annotations

from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy.engine import URL


ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / "deploy" / ".env.local"


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def main() -> None:
    settings = read_env_file(ENV_FILE)
    password = settings["SUPABASE_SOURCE_PASSWORD"]
    reader_password = settings["SUPABASE_SOURCE_READER_PASSWORD"]
    reader = "propclue_reader"
    connect_kwargs = {
        "host": settings["SUPABASE_SOURCE_PG_HOST"],
        "port": int(settings["SUPABASE_SOURCE_PG_PORT"]),
        "dbname": settings["SUPABASE_SOURCE_PG_DATABASE"],
        "user": settings["SUPABASE_SOURCE_PG_USER"],
        "password": password,
        "sslmode": "require",
    }
    with psycopg.connect(**connect_kwargs) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (reader,)
        ).fetchone()
        if exists:
            connection.execute(
                sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(reader), sql.Literal(reader_password)
                )
            )
        else:
            connection.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(reader), sql.Literal(reader_password)
                )
            )
        connection.execute(
            sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(
                sql.Identifier(reader)
            )
        )
        connection.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(settings["SUPABASE_SOURCE_PG_DATABASE"]),
                sql.Identifier(reader),
            )
        )
        connection.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(reader)))
        connection.execute(
            sql.SQL("GRANT SELECT ON TABLE public.cities, public.localities, public.listings, public.top_builders TO {}").format(
                sql.Identifier(reader)
            )
        )
        connection.commit()

    # Supavisor's shared pooler requires the project reference in the login
    # name, just as it does for the built-in postgres role.
    project_ref = settings["SUPABASE_SOURCE_PG_USER"].rsplit(".", 1)[-1]
    pooler_username = f"{reader}.{project_ref}"
    reader_url = URL.create(
        "postgresql+psycopg",
        username=pooler_username,
        password=reader_password,
        host=settings["SUPABASE_SOURCE_PG_HOST"],
        port=int(settings["SUPABASE_SOURCE_PG_PORT"]),
        database=settings["SUPABASE_SOURCE_PG_DATABASE"],
        query={"sslmode": "require"},
    ).render_as_string(hide_password=False)
    settings["PROPCLUE_SOURCE_DATABASE_URL"] = reader_url
    ENV_FILE.write_text("\n".join(f"{key}={value}" for key, value in settings.items()) + "\n", encoding="utf-8")
    print("Created propclue_reader with SELECT access to the four catalogue tables.")


if __name__ == "__main__":
    main()
