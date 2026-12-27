"""Emit only allowlisted operational measurements, never raw state or exceptions."""

from contextlib import contextmanager
from functools import lru_cache
from uuid import UUID

import structlog

from app.core.config import settings


@lru_cache
def client():
    from langfuse import Langfuse

    if not all(
        (settings.langfuse_public_key, settings.langfuse_secret_key, settings.langfuse_base_url)
    ):
        raise ValueError("Missing trace configuration")
    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=settings.langfuse_base_url,
    )


@contextmanager
def span(correlation, name):
    fields = {}
    observation = None
    if settings.langfuse_enabled:
        try:
            observation = client().start_observation(
                name=name, as_type="span", trace_context={"trace_id": UUID(str(correlation)).hex}
            )
        except Exception as exc:  # noqa: BLE001
            structlog.get_logger().warning("telemetry unavailable", kind=type(exc).__name__)
    try:
        yield fields
        fields.setdefault("result", "ok")
    except Exception as exc:
        fields["error"] = type(exc).__name__
        raise
    finally:
        if observation is not None:
            try:
                observation.update(
                    output={
                        k: v
                        for k, v in fields.items()
                        if k
                        in {
                            "result",
                            "error",
                            "language",
                            "missing",
                            "count",
                            "confidence",
                            "provider",
                            "tokens",
                            "risk",
                            "policy",
                            "refs",
                            "review",
                            "attempt",
                            "handoff",
                            "ms",
                        }
                    }
                )
                observation.end()
            except Exception as exc:  # noqa: BLE001
                structlog.get_logger().warning("trace export failed", kind=type(exc).__name__)
