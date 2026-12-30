"""Linked department tasks, their dependencies and transfer history. 008 is reserved for C."""

from alembic import op

revision = "010"
down_revision = "009"


def upgrade():
    op.execute("""
    CREATE TABLE grievance_tasks (
        org uuid NOT NULL,
        id uuid NOT NULL,
        seq bigint GENERATED ALWAYS AS IDENTITY,
        gid uuid NOT NULL,
        title text NOT NULL CHECK(length(title) BETWEEN 1 AND 200),
        note text NOT NULL DEFAULT '' CHECK(length(note) <= 500),
        department text NOT NULL,
        owner uuid,
        deadline timestamptz,
        status text NOT NULL DEFAULT 'READY'
            CHECK(status IN ('READY','BLOCKED','IN_PROGRESS','DONE','ESCALATED')),
        required boolean NOT NULL DEFAULT true,
        progress_version int NOT NULL DEFAULT 0,
        transfer_count int NOT NULL DEFAULT 0,
        escalated_to uuid,
        escalation_reason text,
        created timestamptz NOT NULL DEFAULT now(),
        created_by uuid,
        completed timestamptz,
        PRIMARY KEY(org,id),
        FOREIGN KEY(org,gid) REFERENCES grievances,
        FOREIGN KEY(org,department) REFERENCES departments);
    CREATE INDEX task_case ON grievance_tasks(org,gid);
    CREATE INDEX task_owner ON grievance_tasks(org,owner) WHERE status<>'DONE';
    CREATE TABLE task_dependencies (
        org uuid NOT NULL,
        task uuid NOT NULL,
        needs uuid NOT NULL,
        PRIMARY KEY(org,task,needs),
        CHECK(task<>needs),
        FOREIGN KEY(org,task) REFERENCES grievance_tasks ON DELETE CASCADE,
        FOREIGN KEY(org,needs) REFERENCES grievance_tasks ON DELETE CASCADE);
    CREATE TABLE task_transfers (
        org uuid NOT NULL,
        id bigint GENERATED ALWAYS AS IDENTITY,
        task uuid NOT NULL,
        from_department text NOT NULL,
        to_department text NOT NULL,
        from_owner uuid,
        to_owner uuid,
        reason text NOT NULL,
        progress_version int NOT NULL,
        loop_stopped boolean NOT NULL DEFAULT false,
        actor uuid,
        created timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(org,id),
        FOREIGN KEY(org,task) REFERENCES grievance_tasks ON DELETE CASCADE);
    CREATE INDEX task_transfer_history ON task_transfers(org,task,id);
    """)


def downgrade():
    op.execute("""
    DROP TABLE task_transfers;
    DROP TABLE task_dependencies;
    DROP TABLE grievance_tasks;
    """)
