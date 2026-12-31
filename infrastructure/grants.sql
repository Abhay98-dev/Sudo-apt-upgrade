-- Example after migrations and checkpoint setup. Create the login separately.
grant usage on schema civic to civic_app;
grant select,insert,update on all tables in schema civic to civic_app;
grant usage,select on all sequences in schema civic to civic_app;
revoke update on civic.audit_logs,civic.status_history,civic.alembic_version from civic_app;
revoke insert on civic.alembic_version from civic_app;
revoke update on civic.organization_memberships from civic_app;
revoke insert,update,delete on civic.verified_answers,civic.master,civic.directory,civic.catalogs,civic.precedents from civic_app;
revoke insert,update,delete on civic.category_embeddings,civic.historical_cases,civic.historical_case_embeddings from civic_app;
-- New users can enroll only with database defaults (citizen, no clearance).
revoke insert on civic.organization_memberships from civic_app;
grant insert(org,uid) on civic.organization_memberships to civic_app;
revoke update on civic.mock_receipts,civic.processed_actions from civic_app;
revoke update on civic.policy_changes,civic.deadline_history from civic_app;
revoke insert,update,delete on civic.decision_audit from civic_app;
-- WhatsApp message ids are purged after a week by civic.whatsapp_purge.
grant delete on civic.whatsapp_processed_messages to civic_app;
-- The consent ledger is append-only: a withdrawal is a new row, never an edit.
revoke update on civic.consent_events from civic_app;
