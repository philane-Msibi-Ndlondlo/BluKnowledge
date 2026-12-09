"""Explicitly assign quarantined legacy documents to a development organisation.

Dry-run by default. This script never infers an organisation from email addresses and
never assigns ownership unless --owner-user-id is supplied.
"""

import argparse

from sqlalchemy import func, select, update

from app.database.connection import SessionLocal
from app.database.models import AppUser, Document, Organization, OrganizationMembership
from app.security.audit import record_audit
from app.security.context import AppRole, AuthContext


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--organization-id", required=True, help="Exact Clerk organisation ID")
    parser.add_argument("--organization-name", required=True)
    parser.add_argument("--actor-user-id", required=True, help="Clerk user ID performing the migration")
    parser.add_argument("--owner-user-id", help="Optional Clerk user ID to own all assigned documents")
    parser.add_argument("--apply", action="store_true", help="Persist the assignment")
    parser.add_argument("--confirm", help="Required with --apply: ASSIGN_LEGACY_DOCUMENTS")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    with SessionLocal.begin() as session:
        count = session.scalar(select(func.count(Document.id)).where(Document.organization_id.is_(None))) or 0
        print(f"Legacy documents awaiting assignment: {count}")
        if not args.apply:
            print("Dry run only. Re-run with --apply --confirm ASSIGN_LEGACY_DOCUMENTS after checking the identifiers.")
            return
        if args.confirm != "ASSIGN_LEGACY_DOCUMENTS":
            raise SystemExit("Refusing to apply: exact --confirm value is required")

        organization = session.get(Organization, args.organization_id)
        if organization is None:
            session.add(Organization(id=args.organization_id, name=args.organization_name))
        else:
            organization.name = args.organization_name

        for user_id in {args.actor_user_id, args.owner_user_id} - {None}:
            if session.get(AppUser, user_id) is None:
                session.add(AppUser(id=user_id))
        session.flush()

        membership = session.get(OrganizationMembership, (args.organization_id, args.actor_user_id))
        if membership is None:
            session.add(OrganizationMembership(organization_id=args.organization_id, user_id=args.actor_user_id, role=AppRole.ADMINISTRATOR.value, status="active"))
        else:
            membership.role = AppRole.ADMINISTRATOR.value
            membership.status = "active"
        session.flush()

        values: dict[str, str] = {"organization_id": args.organization_id}
        if args.owner_user_id:
            values["owner_user_id"] = args.owner_user_id
        result = session.execute(update(Document).where(Document.organization_id.is_(None)).values(**values))
        context = AuthContext(user_id=args.actor_user_id, organization_id=args.organization_id, role=AppRole.ADMINISTRATOR)
        record_audit(session, context, "legacy_documents.assigned", "workspace", args.organization_id, {"document_count": result.rowcount, "owner_assigned": bool(args.owner_user_id)})
        print(f"Assigned {result.rowcount} documents to {args.organization_id}.")


if __name__ == "__main__":
    main()
