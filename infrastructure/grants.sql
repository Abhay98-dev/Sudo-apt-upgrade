-- Example after migrations and checkpoint setup. Create the login separately.
grant usage on schema civic to civic_app;
grant select,insert,update on all tables in schema civic to civic_app;
grant usage,select on all sequences in schema civic to civic_app;
revoke update on civic.audit_logs,civic.status_history,civic.alembic_version from civic_app;
revoke insert on civic.alembic_version from civic_app;
revoke update on civic.organization_memberships from civic_app;
