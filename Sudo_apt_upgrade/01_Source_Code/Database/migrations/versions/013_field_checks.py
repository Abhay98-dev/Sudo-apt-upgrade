"""Private photo descriptors, versioned evidence review and preventive inspections."""

from alembic import op

revision = "013"
down_revision = "012"


def upgrade():
    op.execute("""
    ALTER TABLE attachments ADD COLUMN photo jsonb;
    CREATE INDEX photo_archive ON attachments(org,created DESC)
        WHERE verified AND photo IS NOT NULL AND gid IS NOT NULL;
    CREATE INDEX photo_exact ON attachments(org,(photo->>'sha256'))
        WHERE verified AND photo IS NOT NULL AND gid IS NOT NULL;
    CREATE TABLE evidence_checks (
        org uuid, gid uuid, attachment uuid, version int NOT NULL,
        before_id uuid, report jsonb NOT NULL, note text NOT NULL,
        created timestamptz NOT NULL DEFAULT now(), decision text,
        reviewer uuid, reason text, decided_at timestamptz,
        PRIMARY KEY(org,gid,attachment),
        FOREIGN KEY(org,gid) REFERENCES grievances,
        FOREIGN KEY(org,attachment) REFERENCES attachments,
        FOREIGN KEY(org,before_id) REFERENCES attachments,
        FOREIGN KEY(org,reviewer) REFERENCES organization_memberships,
        CHECK(decision IN ('approved','rejected')),
        CHECK((decision IS NULL AND reviewer IS NULL AND reason IS NULL AND decided_at IS NULL)
            OR (decision IS NOT NULL AND reviewer IS NOT NULL AND reason IS NOT NULL AND decided_at IS NOT NULL))
    );
    CREATE UNIQUE INDEX active_evidence ON evidence_checks(org,gid,version)
        WHERE decision IS DISTINCT FROM 'rejected';
    CREATE INDEX pending_evidence ON evidence_checks(org,created) WHERE decision IS NULL;
    CREATE TABLE inspection_reviews (
        org uuid, proposal text, officer uuid, decision text NOT NULL
            CHECK(decision IN ('recommended','declined')),
        citations jsonb NOT NULL, reason text NOT NULL, created timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(org,proposal,officer),
        FOREIGN KEY(org,officer) REFERENCES officer_profiles
    );
    REVOKE ALL ON evidence_checks,inspection_reviews FROM PUBLIC;
    """)


def downgrade():
    op.execute("""
    DROP TABLE inspection_reviews,evidence_checks;
    ALTER TABLE attachments DROP COLUMN photo;
    """)
