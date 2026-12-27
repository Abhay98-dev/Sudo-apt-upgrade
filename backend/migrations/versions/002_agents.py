"""Versioned master snapshots, citizen drafts and dispatch receipts."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""
    CREATE TABLE catalogs(org uuid references organizations,revision text,active boolean default true,created timestamptz default now(),primary key(org,revision));
    CREATE UNIQUE INDEX current_master ON catalogs(org) WHERE active;
    CREATE TABLE directory(org uuid,revision text,code text,data jsonb,primary key(org,revision,code),foreign key(org,revision) references catalogs);
    CREATE TABLE master(org uuid,revision text,code text,dept text,version int,data jsonb,primary key(org,revision,code),foreign key(org,revision,dept) references directory,foreign key(org,code,version) references policy_rules);
    CREATE TABLE precedents(org uuid,revision text,ref text,category text,data jsonb,case_id uuid,primary key(org,revision,ref),foreign key(org,revision,category) references master,foreign key(org,case_id) references historical_cases);
    CREATE INDEX case_words ON historical_cases USING gin(to_tsvector('simple',description));
    CREATE TABLE drafts(org uuid,id uuid default gen_random_uuid(),owner_id uuid,version int default 1,body jsonb,analysis jsonb,gid uuid,created timestamptz default now(),primary key(org,id),foreign key(org,owner_id) references organization_memberships,foreign key(org,gid) references grievances);
    ALTER TABLE grievances ADD COLUMN identity_hidden boolean not null default false,ADD COLUMN intake jsonb,ADD COLUMN trace_id uuid default gen_random_uuid(),ADD COLUMN scanned timestamptz;
    ALTER TABLE audit_logs ADD COLUMN actor_type text generated always as (case when actor is null then 'AI_SYSTEM' else 'HUMAN' end) stored;
    CREATE TABLE mock_receipts(id uuid primary key,body jsonb not null,created timestamptz default now());
    CREATE TABLE verified_answers(org uuid,gid uuid,category text,version int,answer text not null,source text not null,primary key(org,gid),foreign key(org,gid) references grievances,foreign key(org,category,version) references policy_rules);
    """)


def downgrade():
    raise RuntimeError("Preserve confirmed records. Restore a reviewed backup for rollback.")
