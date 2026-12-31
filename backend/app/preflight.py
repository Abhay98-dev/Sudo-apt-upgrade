"""Offline configuration check by default. Never print secrets or provider responses."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from alembic.config import Config
from alembic.script import ScriptDirectory
from dotenv import dotenv_values

from app.core.config import settings


def public_trace(cfg):
    # Only display an operator-reviewed link on the configured HTTPS host.
    url = cfg.judge_trace_url
    if not cfg.langfuse_enabled or not url or "\\" in url or any(c.isspace() for c in url):
        return None
    try:
        host = urlsplit(cfg.langfuse_base_url)
        target = urlsplit(url)
        if (
            target.scheme == host.scheme == "https"
            and target.hostname
            and target.netloc == host.netloc
            and not target.username
            and not target.password
            and not target.query
            and not target.fragment
            and target.path.startswith("/")
            and len(target.path) > 1
        ):
            return url
    except ValueError:
        return None
    return None


def config_status(cfg):
    return {
        "database_url": bool(cfg.database_url),
        "supabase_https": cfg.supabase_url.startswith("https://"),
        "storage_credential": bool(cfg.storage_service_credential),
        "ai_enabled": cfg.ai_enabled,
        "learn_from_closures": cfg.learn_from_closures,
        "gemini_text": bool(cfg.gemini_api_key and cfg.gemini_model),
        "embedding": bool(cfg.gemini_api_key and cfg.embedding_model),
        "fallback": bool(
            cfg.fallback_enabled
            and cfg.fallback_ai_model
            and cfg.fallback_ai_api_key
            and cfg.fallback_ai_base_url.startswith("https://")
        ),
        "speech": bool(
            cfg.speech_api_key and cfg.speech_model and cfg.speech_url.startswith("https://")
        ),
        "smtp": bool(cfg.smtp_host and cfg.smtp_from),
        "langfuse": bool(
            cfg.langfuse_enabled
            and cfg.langfuse_base_url
            and cfg.langfuse_secret_key
            and cfg.langfuse_public_key
        ),
        "judge_link": bool(public_trace(cfg)),
        "mock_token": len(cfg.mock_token) >= 24,
        "auto_route": cfg.auto_route,
        "auto_link": cfg.auto_link,
        "auto_resolution": cfg.auto_resolution,
    }


def inspect_database(s):
    from app.ai.providers import space

    versions = [
        row["version_num"]
        for row in s.rows("select version_num from civic.alembic_version order by version_num")
    ]
    version = ",".join(versions) or None
    expected = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    result = {"version": version, "head": expected, "current": version == expected}
    if version == "workflows":
        result["blocker"] = (
            "Experimental workflows schema. Use a separate migrated demo database. Never stamp over this schema."
        )
    if result["current"]:
        missing = s.rows("""select name from unnest(array['grievance_tasks','task_transfers',
          'task_dependencies','whatsapp_sessions','consent_events','inspection_reviews','evidence_checks','decision_audit']) as t(name)
          where to_regclass('civic.'||name) is null""")
        if missing:
            result.update(current=False, missing_tables=[r["name"] for r in missing])
            return result
        result["catalog"] = s.one(
            """select left(c.revision,12) revision,c.generation,
        (select count(*) from directory where org=c.org and revision=c.revision) departments,
        (select count(*) from precedents where org=c.org and revision=c.revision) records,
        (select count(*) from master m where m.org=c.org and m.revision=c.revision) categories,
        (select count(*) from category_embeddings e where e.org=c.org and e.revision=c.revision and model=:m and vector_norm(e.embedding)>0) category_vectors,
        (select count(case_id) from precedents p where p.org=c.org and p.revision=c.revision) eligible_history,
        (select count(*) from precedents p join historical_case_embeddings e on p.org=e.org and p.case_id=e.id where p.org=c.org and p.revision=c.revision and model=:m and vector_norm(e.embedding)>0) history_vectors,
        (select count(*) from learned_cases l where l.org=c.org and l.revision=c.revision and l.model=:m and state='ready') learned_vectors
        from catalogs c where c.active and c.org=:o""",
            o=settings.org_id,
            m=space(),
        )
        if result["catalog"]:
            result["catalog"] = dict(result["catalog"])
            from app.catalog import read

            result["catalog"]["official_v1"] = bool(
                s.one(
                    "select 1 from catalogs where org=:o and revision=:r and active and generation=1",
                    o=settings.org_id,
                    r=read()[0],
                )
            )
            if settings.local_embedding_model:
                from app.ai.embedding_backup import space as local_space

                result["catalog"]["local_history_vectors"] = s.one(
                    """select count(*) n from precedents p join catalogs c using(org,revision)
                join historical_case_embeddings e on e.org=p.org and e.id=p.case_id
                where p.org=:o and c.active and e.model=:m and vector_norm(e.embedding)>0""",
                    o=settings.org_id,
                    m=local_space(),
                )["n"]
        result["activity"] = dict(
            s.one(
                """select
          (select count(*) from ai_runs r join outbox_events e on e.id=r.event where e.org=:o and r.state='SUCCEEDED') successful_runs,
          (select count(*) from notifications where org=:o) inbox_entries,
          (select count(*) from verified_answers where org=:o) verified_answers,
          count(*) filter(where actor='AI_SYSTEM' and event='workflow.assigned') auto_assigned,
          count(*) filter(where actor='AI_SYSTEM' and event='workflow.resolution_proposed') auto_proposed,
          count(*) filter(where actor='AI_SYSTEM' and (confidence is null or reasoning is null or model is null)) incomplete_ai_records
          from decision_audit where org=:o""",
                o=settings.org_id,
            )
        )
        result["orphan_receipts"] = s.one(
            "select count(*) n from mock_receipts r left join outbox_events e using(id) where e.id is null"
        )["n"]
        result["receipt_fk_validated"] = s.one(
            "select convalidated from pg_constraint where conname='receipt_event' and conrelid='civic.mock_receipts'::regclass"
        )["convalidated"]
    return result


def judge_blockers(info, cfg):
    c = info.get("catalog") or {}
    issues = []
    if not info["current"]:
        return [info.get("blocker", "Migration mismatch or missing tables")]
    if not c.get("official_v1") or (
        c.get("categories"),
        c.get("departments"),
        c.get("records"),
    ) != (30, 20, 800):
        issues.append("Official V1 catalog is not active and complete")
    if (
        not c.get("eligible_history")
        or c.get("eligible_history") != c.get("history_vectors")
        or c.get("categories") != c.get("category_vectors")
    ):
        issues.append("Check active model and vector coverage")
    status = config_status(cfg)
    if not status["langfuse"] or not status["judge_link"]:
        issues.append("Configure Langfuse and an approved public trace")
    if not (cfg.ai_enabled and cfg.auto_route):
        issues.append("AI routing disabled")
    if not (
        cfg.auto_resolution
        and cfg.information_categories
        and (info["activity"]["verified_answers"] or cfg.demo_status_register)
    ):
        issues.append("No configured trusted information path")
    if cfg.local_embedding_model and c.get("local_history_vectors") != c.get("eligible_history"):
        issues.append("Local fallback index incomplete")
    return issues


def verify_trace(cfg):
    """An anonymous GET only checks reachability. Verify actual visibility in a private browser."""
    import httpx

    from app.ai.telemetry import client

    url = public_trace(cfg)
    if not url or not config_status(cfg)["langfuse"]:
        return False
    try:
        if not client().auth_check():
            return False
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=8) as http:
            response = http.get(url)
        return response.status_code == 200 and "text/html" in response.headers.get(
            "content-type", ""
        )
    except Exception:  # noqa: BLE001 - never echo credentials or a provider response
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--database",
        action="store_true",
        help="Read schema version and catalog counts on configured PostgreSQL",
    )
    parser.add_argument(
        "--judge",
        action="store_true",
        help="Read-only V1 rehearsal checks. Exit nonzero on blockers.",
    )
    parser.add_argument(
        "--verify-trace",
        action="store_true",
        help="Check hosted authentication and anonymous link reachability",
    )
    args = parser.parse_args()
    frontend = dotenv_values(Path(__file__).resolve().parents[2] / "frontend/.env")
    result = {
        "configuration_only": config_status(settings),
        "frontend_env_file": {
            "auth_url_matches": bool(
                settings.supabase_url and frontend.get("VITE_SUPABASE_URL") == settings.supabase_url
            ),
            "public_key_present": bool(frontend.get("VITE_SUPABASE_PUBLIC_KEY")),
            "explicit_api_url": bool(frontend.get("VITE_API_URL")),
        },
    }
    if args.database or args.judge:
        from app.core.database import db

        with db() as s:
            s.run("SET TRANSACTION READ ONLY")
            result["database"] = inspect_database(s)
    if args.judge:
        result["blockers"] = judge_blockers(result["database"], settings)
    if args.verify_trace:
        result["trace_auth_and_http"] = verify_trace(settings)
    print(json.dumps(result, indent=2))
    if result.get("blockers") or result.get("trace_auth_and_http") is False:
        raise SystemExit(1)
