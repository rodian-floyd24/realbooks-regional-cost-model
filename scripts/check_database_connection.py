"""Check access to the configured RealBooks MariaDB without reading row data."""

from realbooks_cost_model.database import connect


def main() -> None:
    """Prove a read-only transaction, run a constant query, and close."""

    connection = None
    try:
        connection = connect()
        with connection.cursor() as cursor:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
            cursor.execute("START TRANSACTION READ ONLY")
            cursor.execute("SELECT @@tx_read_only")
            read_only = cursor.fetchone()
            if read_only != (1,):
                raise RuntimeError("Database did not confirm read-only mode")
            cursor.execute("SELECT 1")
            result = cursor.fetchone()
        if result != (1,):
            raise RuntimeError(f"Unexpected database health-check result: {result!r}")
        print("Read-only database connection successful.")
    except Exception:
        raise SystemExit(
            "Read-only database connectivity check failed; verify VPN/private "
            "routing, REALBOOKS_DB_* configuration, database grants, and service "
            "availability."
        ) from None
    finally:
        if connection is not None:
            connection.rollback()
            connection.close()


if __name__ == "__main__":
    main()
