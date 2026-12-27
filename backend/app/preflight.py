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

    check = s.one("""select version_num from civic.alembic_version""")
    version = check["version_num"] if check else None
    expected = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    result = {"version": version, "head": expected, "current": version == expected}
    if result["current"]:
        result["catalog"] = s.one(
            """select left(c.revision,12) revision,
        (select count(*) from master m where m.org=c.org and m.revision=c.revision) categories,
        (select count(*) from category_embeddings e where e.org=c.org and e.revision=c.revision and model=:m) category_vectors,
        (select count(case_id) from precedents p where p.org=c.org and p.revision=c.revision) eligible_history,
        (select count(*) from precedents p join historical_case_embeddings e on p.org=e.org and p.case_id=e.id where p.org=c.org and p.revision=c.revision and model=:m) history_vectors,
        (select count(*) from learned_cases l where l.org=c.org and l.revision=c.revision and l.model=:m and state='ready') learned_vectors
        from catalogs c where c.active and c.org=:o""",
            o=settings.org_id,
            m=space(),
        )
        if result["catalog"]:
            result["catalog"] = dict(result["catalog"])
        result["orphan_receipts"] = s.one(
            "select count(*) n from mock_receipts r left join outbox_events e using(id) where e.id is null"
        )["n"]
        result["receipt_fk_validated"] = s.one(
            "select convalidated from pg_constraint where conname='receipt_event' and conrelid='civic.mock_receipts'::regclass"
        )["convalidated"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--database",
        action="store_true",
        help="Read schema version and catalog counts on configured PostgreSQL",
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
    if args.database:
        from app.core.database import db

        with db() as s:
            s.run("SET TRANSACTION READ ONLY")
            result["database"] = inspect_database(s)
    print(json.dumps(result, indent=2))
