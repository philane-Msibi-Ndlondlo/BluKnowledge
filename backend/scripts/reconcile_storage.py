from __future__ import annotations

import argparse
import json

from sqlalchemy import select

from app.database.connection import SessionLocal
from app.database.models import DocumentFile
from app.storage import get_object_storage


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare private object storage with PostgreSQL metadata")
    parser.add_argument("--delete-orphans", action="store_true")
    parser.add_argument("--confirm", default="")
    args = parser.parse_args()
    if args.delete_orphans and args.confirm != "DELETE_ORPHANS":
        raise SystemExit("--delete-orphans requires --confirm DELETE_ORPHANS")

    storage = get_object_storage()
    with SessionLocal() as session:
        database_keys = set(session.scalars(select(DocumentFile.object_key)).all())
    storage_keys = set(storage.list_keys("organizations/"))
    missing = sorted(database_keys - storage_keys)
    orphaned = sorted(storage_keys - database_keys)
    deleted: list[str] = []
    if args.delete_orphans:
        for key in orphaned:
            storage.delete(key)
            deleted.append(key)
    print(json.dumps({
        "provider": storage.provider_name,
        "database_objects": len(database_keys),
        "storage_objects": len(storage_keys),
        "missing_objects": missing,
        "orphan_objects": orphaned,
        "deleted_orphans": deleted,
    }, indent=2))


if __name__ == "__main__":
    main()
