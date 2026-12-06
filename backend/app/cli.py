"""Command-line maintenance tasks (retention purge for expired sessions)."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import datetime

from app.db.config import get_retention_days
from app.db.database import create_db_engine, create_session_factory
from app.repositories import PurgeResult, SessionRepository


def run_purge_expired(
    *,
    retention_days: int | None = None,
    database_url: str | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
) -> PurgeResult:
    """Purge finished sessions older than ``retention_days`` from the database."""
    days = get_retention_days() if retention_days is None else retention_days
    if days < 0:
        raise ValueError("retention_days must be >= 0.")

    engine = create_db_engine(database_url)
    try:
        session_factory = create_session_factory(engine)
        with session_factory() as db:
            repo = SessionRepository(db)
            return repo.purge_expired_sessions(
                retention_days=days,
                now=now,
                dry_run=dry_run,
            )
    finally:
        engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``python -m app.cli``."""
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description="Maintenance CLI for AI Meeting Translation Assistant.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    purge_parser = subparsers.add_parser(
        "purge_expired",
        help="Hard-delete finished sessions older than RETENTION_DAYS.",
    )
    purge_parser.add_argument(
        "--retention-days",
        type=int,
        default=None,
        help="Override RETENTION_DAYS environment variable (must be >= 0).",
    )
    purge_parser.add_argument(
        "--database-url",
        type=str,
        default=None,
        help="Override DATABASE_URL environment variable.",
    )
    purge_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report how many expired sessions match without deleting them.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entrypoint for ``python -m app.cli``."""
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(levelname)s %(name)s: %(message)s",
        )

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "purge_expired":
        try:
            result = run_purge_expired(
                retention_days=args.retention_days,
                database_url=args.database_url,
                dry_run=args.dry_run,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

        print(
            f"purge_expired matched={result.matched_count} "
            f"purged={result.purged_count} "
            f"retention_days={result.retention_days} "
            f"cutoff={result.cutoff.isoformat()} "
            f"dry_run={result.dry_run}"
        )
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
