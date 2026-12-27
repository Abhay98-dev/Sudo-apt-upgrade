"""Database operator CLI for establishing trusted roles."""

from argparse import ArgumentParser
from uuid import UUID

from app.core.database import db, settings
from app.modules.common import audit

if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument(
        "subject", type=UUID, help="Supabase subject that has signed into this organization"
    )
    parser.add_argument("role", choices=["citizen", "officer", "reviewer", "admin"])
    parser.add_argument("--restricted", action="store_true")
    parser.add_argument("--disable", action="store_true")
    args = parser.parse_args()
    with db.begin() as s:
        from app.modules.common import lock

        lock(s, f"roles:{settings.org_id}")
        if not s.one(
            "update organization_memberships set role=:r,restricted=:v,active=:a where org=:o and uid=:u returning uid",
            o=settings.org_id,
            u=args.subject,
            r=args.role,
            v=args.restricted,
            a=not args.disable,
        ):
            parser.error("No membership. Sign in first.")
        audit(
            s,
            settings.org_id,
            args.subject,
            "operator_role_change",
            role=args.role,
            restricted=args.restricted,
            active=not args.disable,
        )
