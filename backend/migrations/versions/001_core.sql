CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA public;
SET LOCAL search_path=civic,extensions,public;
REVOKE ALL ON SCHEMA civic FROM PUBLIC;
CREATE TABLE organizations(id uuid primary key, name text not null);
CREATE TABLE users(id uuid primary key, email text, email_opt_in boolean not null default false);
CREATE TABLE organization_memberships(
 org uuid references organizations, uid uuid references users, role text not null default 'citizen'
 check(role in ('citizen','officer','reviewer','admin')), restricted boolean not null default false,
 active boolean not null default true, primary key(org,uid));
CREATE TABLE departments(org uuid references organizations, name text, enabled boolean not null default true, primary key(org,name));
CREATE TABLE officer_profiles(org uuid, uid uuid, department text not null, available boolean not null default true,
 capacity int not null check(capacity between 1 and 500),primary key(org,uid),foreign key(org,uid) references organization_memberships,foreign key(org,department) references departments);
CREATE TABLE policy_rules(org uuid, category text, version int, department text not null, radius int check(radius between 0 and 2000),
 restricted boolean not null, review boolean not null, active boolean not null default true, created timestamptz default now(),author uuid references users,
 primary key(org,category,version),foreign key(org,department) references departments,check(not restricted or (review and radius=0)));
CREATE TABLE sla_rules(org uuid,category text,version int,priority text,hours int check(hours>0),primary key(org,category,version,priority),foreign key(org,category,version) references policy_rules);
CREATE TABLE incidents(org uuid references organizations,id uuid default gen_random_uuid(), category text not null, point geography(Point,4326) not null,
 asset text, status text default 'ASSIGNED' check(status in ('ASSIGNED','IN_PROGRESS','RESOLVED')), created timestamptz default now(),primary key(org,id));
CREATE INDEX nearby ON incidents USING gist(point);
CREATE TABLE grievances(
 org uuid, id uuid default gen_random_uuid(), tracking_id text unique not null, citizen uuid not null, original_text text not null check(length(original_text) between 5 and 5000),
 language text,restricted boolean not null,category text, asset text, incident uuid, officer uuid, priority text,policy_version int,
 status text not null default 'SUBMITTED' check(status in ('SUBMITTED','TRIAGE','ASSIGNED','IN_PROGRESS','AWAITING_CLARIFICATION','UNDER_REVIEW','RESOLVED','CLOSED','REOPENED')),
 processing_status text not null check(processing_status in ('QUEUED','RUNNING','WAITING_FOR_INPUT','WAITING_FOR_REVIEW','SUCCEEDED','RETRYING','FAILED','MANUAL_REQUIRED')),
 created timestamptz default now(),due timestamptz,resolved timestamptz,level int default 0, version int default 1, input_version int default 1,estimate jsonb,
 primary key(org,id),foreign key(org,citizen) references organization_memberships,foreign key(org,incident) references incidents,foreign key(org,officer) references officer_profiles,
 foreign key(org,category,policy_version,priority) references sla_rules,check(not restricted or incident is null));
CREATE INDEX own ON grievances(org,citizen,created desc);
CREATE INDEX queue ON grievances(org,officer,status);
CREATE INDEX triage ON grievances(org,status,created desc);
CREATE INDEX deadline ON grievances(due) where resolved is null;
CREATE INDEX linked ON grievances(org,incident);
CREATE TABLE grievance_locations(org uuid,gid uuid, point geography(Point,4326) not null,accuracy float,source text,address text,confirmed_at timestamptz default now(),primary key(org,gid),foreign key(org,gid) references grievances);
CREATE TABLE attachments(org uuid,id uuid default gen_random_uuid(),owner_id uuid,gid uuid,mime text,size int,verified boolean default false,created timestamptz default now(),transcript text,consent boolean default false,
 primary key(org,id),foreign key(org,owner_id) references organization_memberships,foreign key(org,gid) references grievances);
CREATE TABLE assignments(org uuid,id uuid primary key default gen_random_uuid(),gid uuid,incident uuid,officer uuid not null,started timestamptz default now(),ended timestamptz,
 foreign key(org,gid) references grievances,foreign key(org,incident) references incidents,foreign key(org,officer) references officer_profiles,check(num_nonnulls(gid,incident)=1));
CREATE UNIQUE INDEX one_assignment ON assignments(org,gid) WHERE ended is null;
CREATE UNIQUE INDEX shared_assignment ON assignments(org,incident) WHERE ended is null;
CREATE TABLE status_history(org uuid,gid uuid,id bigint generated always as identity primary key,status text,actor uuid,note text,created timestamptz default now(),foreign key(org,gid) references grievances);
CREATE INDEX timeline ON status_history(org,gid,id);
CREATE TABLE audit_logs(id bigint generated always as identity primary key,org uuid references organizations,actor uuid,target uuid,event text,details jsonb,created timestamptz default now());
CREATE TABLE human_reviews(org uuid,id uuid default gen_random_uuid(),gid uuid,version int default 1,case_version int,proposal jsonb,reason text,evidence jsonb,decision text,reviewer uuid,comment text,created timestamptz default now(),
 primary key(org,id),foreign key(org,gid) references grievances,foreign key(org,reviewer) references organization_memberships);
CREATE UNIQUE INDEX waiting ON human_reviews(org,gid) WHERE decision is null;
CREATE TABLE outbox_events(org uuid references organizations,id uuid primary key default gen_random_uuid(),gid uuid,kind text,payload jsonb,created timestamptz default now(),next_at timestamptz default now(),published timestamptz,lease uuid,attempts int default 0,done boolean default false,foreign key(org,gid) references grievances);
CREATE INDEX pending ON outbox_events(next_at) WHERE not done;
CREATE TABLE ai_runs(id uuid primary key default gen_random_uuid(),event uuid references outbox_events,attempt int,state text,usage jsonb,error text,created timestamptz default now(),unique(event,attempt));
CREATE TABLE processed_actions(id uuid primary key references outbox_events,created timestamptz default now());
CREATE TABLE idempotency_keys(org uuid,uid uuid,key text,hash text,gid uuid,primary key(org,uid,key),foreign key(org,gid) references grievances,foreign key(org,uid) references organization_memberships);
CREATE TABLE notifications(org uuid,uid uuid,event uuid references outbox_events,gid uuid,message text,seen boolean default false,created timestamptz default now(),primary key(org,uid,event),foreign key(org,uid) references organization_memberships,foreign key(org,gid) references grievances);
CREATE TABLE escalations(org uuid,gid uuid,level int,due timestamptz,created timestamptz default now(),primary key(org,gid,due,level),foreign key(org,gid) references grievances);
CREATE TABLE feedback(org uuid,gid uuid,score int check(score between 1 and 5),note text,primary key(org,gid),foreign key(org,gid) references grievances);
CREATE TABLE historical_cases(org uuid references organizations,id uuid,category text,description text,outcome text,hours float check(hours>0),source text,primary key(org,id));
CREATE TABLE historical_case_embeddings(org uuid,id uuid,model text,embedding vector(768),primary key(org,id,model),foreign key(org,id) references historical_cases);
CREATE TABLE incident_embeddings(org uuid,id uuid,model text,embedding vector(768),primary key(org,id,model),foreign key(org,id) references incidents);
CREATE TABLE policy_chunks(org uuid,category text,version int,section int,content text,model text,embedding vector(768),primary key(org,category,version,section,model),foreign key(org,category,version) references policy_rules);
