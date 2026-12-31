"""Typed tools for post-confirmation and scheduled workflows."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, TypeAdapter, field_validator
from typing_extensions import TypedDict

from app.ai.guard import screen
from app.ai.retrieval import search
from app.core.config import settings
from app.modules.answers import verified_answer
from app.modules.common import audit, check, history
from app.modules.confidence import enough
from app.modules.priority import floor
from app.modules.registry import officers
from app.modules.reviews import execute
from app.modules.routing import candidates, linkable
from app.modules.schemas import Route
from app.modules.sla import estimate


class Context(BaseModel, allow_inf_nan=False):
    @field_validator("vector")
    @classmethod
    def check_vector(cls, v):
        if v and (len(v) != 768 or not any(v)):
            raise ValueError("Invalid embedding")
        return v

    org: UUID
    gid: UUID
    category: str
    trace: UUID
    vector: list[float] = Field(default_factory=list)
    model: str = ""
    summary: str = ""


class HistoryHit(TypedDict):
    id: str
    hours: float
    outcome: str
    similarity: float


class Nearby(TypedDict):
    id: str
    distance: float
    age: float
    similarity: float | None
    score: float


class Evidence(BaseModel):
    history: list[dict] = Field(default_factory=list)
    references: list[dict] = Field(default_factory=list)
    recommendation: str = ""
    candidates: list[dict] = Field(default_factory=list)
    decision: str = "separate"
    withheld: list[dict] = Field(default_factory=list)
    score: dict | None = None

    @field_validator("history", "candidates")
    @classmethod
    def validate_rows(cls, rows, info):
        shape = HistoryHit if info.field_name == "history" else Nearby
        TypeAdapter(list[shape]).validate_python(rows, strict=True)
        return rows


class Plan(BaseModel):
    route: Route | None = None
    reason: str = ""
    workload: float = Field(0, ge=0, allow_inf_nan=False)
    priority: str = "UNKNOWN"


class Forecast(BaseModel):
    risk: Literal["high", "lower", "insufficient data"]
    samples: int = Field(ge=0)
    load: float = Field(ge=0, allow_inf_nan=False)
    elapsed_hours: float | None = None
    remaining_sla_hours: float | None = None
    remaining_work_high: float | None = None
    overrun_high: float | None = None
    high: float | None = None
    low: float | None = None
    synthetic: bool | None = None


class CaseMemory:
    def run(self, s, c: Context, official: bool) -> Evidence:
        if not official:
            return Evidence(**search(s, c.org, c.category, c.vector)) if c.vector else Evidence()
        rows = s.rows(
            """select p.ref id,h.hours,h.source,h.outcome,p.data->>'department_id' department,
        coalesce(1-(e.embedding <=> cast(:v as vector)),0) similarity,
        ts_rank(to_tsvector('simple',h.description),plainto_tsquery('simple',:q)) lexical,h.description
        from precedents p join catalogs using(org,revision) join historical_cases h on h.org=p.org and h.id=p.case_id
        left join historical_case_embeddings e on e.org=h.org and e.id=h.id and e.model=:m
        where p.org=:o and active and p.category=:c
        UNION ALL
        (select 'LOCAL-'||l.ref::text,l.hours,'CITIZEN_CONFIRMED'::text,l.outcome,m.dept,
        coalesce(1-(l.embedding <=> cast(:v as vector)),0),
        ts_rank(to_tsvector('simple',l.description),plainto_tsquery('simple',:q)),l.description
        from learned_cases l join catalogs using(org,revision)
        join master m on m.org=l.org and m.revision=l.revision and m.code=l.category
        join grievances g on g.org=l.org and g.id=l.gid
        where l.org=:o and active and l.category=:c and l.model=:m and l.state='ready'
          and l.gid<>:gid and g.status='CLOSED' and g.version=l.closure_version
          and not g.restricted and not g.identity_hidden
        order by 6 desc,7 desc,l.updated desc,l.ref limit 2)
        order by similarity desc,lexical desc,source,id limit 5""",
            o=c.org,
            c=c.category,
            v=str(c.vector) if c.vector else None,
            m=c.model,
            q=c.summary,
            gid=c.gid,
        )
        history_rows = [
            dict(r) for r in rows if r["similarity"] >= settings.match_threshold or r["lexical"] > 0
        ]
        history_rows, withheld = screen(history_rows, "description", "outcome")
        for r in history_rows:
            r.pop("description")
        tip = "No matching precedent"
        if history_rows:
            first = history_rows[0]
            tip = f"Check whether the approach in {first['id']} applies. Historical outcome only: {first['outcome']}"
        return Evidence(history=history_rows, recommendation=tip, withheld=withheld)


class DuplicateIntelligence:
    def run(self, s, c: Context, g, policy) -> Evidence:
        check(c.org == g["org"] and c.gid == g["id"] and c.category == policy["category"])
        matches = candidates(s, g, policy, c.vector, c.model)
        matches = [dict(r, id=str(r["id"])) for r in matches]
        if not matches:
            return Evidence()
        best = matches[0]
        strong = (
            best["similarity"] is not None
            and best["score"] >= settings.duplicate_threshold
            and (best["accuracy"] or 0) <= policy["radius"]
            and len(matches) == 1
        )
        return Evidence(
            candidates=matches, decision="likely · verify asset" if strong else "ambiguous · review"
        )


class DecisionPolicy:
    def plan(
        self, s, c: Context, priority: str, policy, master, intake, evidence: Evidence, reason: str
    ) -> Plan:
        rule = master.get(c.category)
        if not policy or not policy["active"] or not policy["enabled"] or (master and not rule):
            return Plan(reason="Unknown or disabled policy")
        if rule:
            priority = floor(rule, intake, settings.crowd_threshold)
            if (
                not intake
                or intake["revision"] != rule["revision"]
                or intake["taluka"] not in rule["talukas"]
                or intake["conflict"]
            ):
                reason = "Jurisdiction or category requires verification"
            elif intake["urgency"] or (intake["affected"] or 0) >= settings.crowd_threshold:
                priority = "URGENT" if priority != "CRITICAL" else priority
                reason = "Public impact needs review"
        if priority not in ("LOW", "MEDIUM") or policy["review"] or policy["restricted"]:
            reason = reason or "Policy or severity requires review"
        # Locally learned evidence is advisory. Autonomous routing still needs
        # curated support, rechecked by routing.assign at mutation time.
        if not any(
            r.get("source") != "CITIZEN_CONFIRMED" and r["similarity"] > settings.match_threshold
            for r in evidence.history
        ):
            reason = reason or "Insufficient historical support"
        if rule and not enough(evidence.score):
            reason = reason or "Combined confidence is too low"
        incident = None
        if evidence.candidates:
            asset = s.one("select asset from grievances where org=:o and id=:i", o=c.org, i=c.gid)[
                "asset"
            ]
            if rule and not reason and linkable(evidence.candidates, asset, policy["radius"]):
                incident = evidence.candidates[0]["id"]
            else:
                reason = "Possible duplicate"
        eligible = [
            r
            for r in officers(s, c.org)
            if r["tier"] == 0
            and r["available"]
            and r["department"] == policy["department"]
            and r["workload"] < r["capacity"]
            and (not policy["restricted"] or r["restricted"])
        ]
        if incident:
            owner = s.one(
                "select officer from assignments where org=:o and incident=:k and ended is null",
                o=c.org,
                k=incident,
            )
            eligible = [r for r in eligible if owner and r["uid"] == owner["officer"]]
        if not eligible or priority == "UNKNOWN":
            return Plan(reason=reason or "No available officer", priority=priority)
        best = min(eligible, key=lambda r: r["workload"] / r["capacity"])
        return Plan(
            route=Route(
                incident=incident,
                category=c.category,
                priority=priority,
                policy_version=policy["version"],
                officer=best["uid"],
            ),
            workload=best["workload"] / best["capacity"],
            priority=priority,
            reason=reason,
        )

    def finalize(self, plan: Plan, prediction: Forecast | None) -> Plan:
        if prediction and prediction.risk == "high" and prediction.load >= 0.9:
            plan.reason = plan.reason or "Predicted delay and near-capacity officer"
        return plan


class PredictiveIntelligence:
    def forecast(self, s, c: Context, plan: Plan) -> Forecast:
        return Forecast(**estimate(s, c.org, c.category, plan.priority, plan.workload))

    def at_deadline(self, forecast: Forecast, hours: float, remaining: float) -> Forecast:
        elapsed = max(0, hours - remaining)
        updates = {"elapsed_hours": round(elapsed, 2), "remaining_sla_hours": round(remaining, 2)}
        if forecast.high is not None:
            updates.update(
                risk="high" if forecast.high > hours else "lower",
                overrun_high=round(max(0, forecast.high - hours), 2),
                # Once the observed case has exceeded the historical range, remaining work is unknown.
                remaining_work_high=round(forecast.high - elapsed, 2)
                if forecast.high > elapsed
                else None,
            )
        return forecast.model_copy(update=updates)

    def prevent(self, ratio: float, forecast: Forecast, remaining_hours: float) -> bool:
        return remaining_hours > 0 and (
            ratio >= settings.preventive_fraction
            or forecast.risk == "high"
            or forecast.load >= 0.95
        )


class Outcome(BaseModel):
    outcome: Literal[
        "stale", "assigned", "review", "manual", "clarification", "resolution_proposed"
    ]
    reason: str


class ActionExecution:
    def run(self, s, event, state) -> Outcome:
        o, i = event["org"], event["gid"]

        def status():
            return s.one("select status,trace_id from grievances where org=:o and id=:i", o=o, i=i)

        previous = status()
        result = execute(s, event, state)
        if result == "stale":
            return Outcome(outcome=result, reason="Already processed or stale")
        reason = state.get("reason") or "Validated route and capacity"
        if (
            result == "assigned"
            and event["kind"] == "analyze"
            and settings.auto_resolution
            and self.resolve(s, o, i)
        ):
            reason = "Verified information from authorized status lookup"
            result = "resolution_proposed"
        if event["kind"] == "resume":
            reason = "Reviewed decision revalidated"
        if result == "review":
            reason = s.one(
                "select reason from human_reviews where org=:o and gid=:i and decision is null",
                o=o,
                i=i,
            )["reason"]
        current = status()
        evidence = state["evidence"]
        score = evidence.get("score") or {}
        reviewer = None
        if event["kind"] == "resume":
            reviewer = s.one(
                "select reviewer from human_reviews where org=:o and gid=:i and id=:r",
                o=o,
                i=i,
                r=event["payload"]["review"],
            )
        # A policy-only abstention has no model prediction. Preserve it as a system event.
        model = evidence.get("classifier") or (
            (
                settings.local_embedding_model
                if state.get("model", "").startswith("ollama:")
                else settings.embedding_model
            )
            if state.get("vector")
            else None
        )
        if not model and evidence.get("method") == "local":
            model = "RapidFuzz/token_set_ratio"
        automated = bool(model and not reviewer and evidence.get("confidence") is not None)
        audit(
            s,
            o,
            i,
            "workflow." + result,
            reviewer["reviewer"] if reviewer else None,
            decision_actor="AI_SYSTEM" if automated else "SYSTEM",
            agent="action",
            previous=previous["status"],
            updated=current["status"],
            refs=[r["id"] for r in state["evidence"].get("history", [])],
            reason=reason,
            outcome=result,
            model=model if automated else None,
            engine="civic-policy-v3",
            method=evidence.get("method"),
            category=evidence.get("category") if not state.get("restricted") else None,
            threshold=settings.decision_threshold if score else None,
            confidence_basis="combined" if score else "classification",
            embedding_model=state.get("model") if state.get("vector") else None,
            trace=current["trace_id"],
            confidence=score.get("total", evidence.get("confidence")) if automated else None,
            historical_similarity=max(
                [r["similarity"] for r in state["evidence"].get("history", [])], default=None
            ),
            combined_confidence=state["evidence"].get("score"),
            policy=state["evidence"].get("policy"),
            review=event["payload"].get("review"),
        )
        return Outcome(outcome=result, reason=reason)

    def resolve(self, s, o, i):
        from app.catalog import rules

        g = s.one("select * from grievances where org=:o and id=:i for update", o=o, i=i)
        rule = rules(s, o).get(g["category"])
        if (
            not rule
            or not rule["auto_resolution_allowed"]
            or rule.get("evidence_mode") in ("before_after", "officer_note")
            or rule["sensitive"]
            or rule["identity_hiding"]
            or g["restricted"]
            or g["input_version"] != 1
            or g["incident"]
            or g["status"] != "ASSIGNED"
            or g["priority"] != "LOW"
        ):
            return False
        if (
            rule["version"] != g["policy_version"]
            or g["category"] not in settings.information_categories
        ):
            return False
        from app.modules.task_gate import has_open_required_tasks

        if has_open_required_tasks(s, o, i):
            return False
        # Validate the exact answer again in the mutation snapshot. The runtime role is read-only on the register.
        answer = verified_answer(s, g, g["category"], g["policy_version"])
        if not answer:
            return False
        updated = s.one(
            """update grievances set status='RESOLVED',resolved=now(),version=version+1
            where org=:o and id=:i and status='ASSIGNED' and not restricted and not identity_hidden
            and (:fixture or exists (select 1 from verified_answers a where a.org=grievances.org
              and a.gid=grievances.id and a.category=grievances.category and a.version=grievances.policy_version
              and a.input_version=grievances.input_version and a.source='authorized_status_lookup'
              and a.answer=:answer))
            returning *""",
            o=o,
            i=i,
            fixture=answer[1],
            answer=answer[0],
        )
        if not updated:
            return False
        s.run(
            "update assignments set ended=now() where org=:o and gid=:i and ended is null", o=o, i=i
        )
        history(s, updated, None, answer[0], "RESOLUTION_PROPOSED")
        return True
