import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from app.core.database import settings
from app.modules.common import audit, check, emit, history, lock, read_master, sensitive


def scope(actor):
    if actor.role == "citizen":
        return "citizen=:u"
    return ("officer=:u and " if actor.role == "officer" else "") + "(not restricted or :allowed)"


def params(actor):
    return {"o": actor.org, "u": actor.uid, "allowed": actor.restricted}


def get(s, actor, gid, locked=False):
    g = s.one(
        "select * from grievances where org=:o and id=:g and "
        + scope(actor)
        + (" for update" if locked else ""),
        **params(actor),
        g=gid,
    )
    check(g, "Case unavailable", 404)
    return g


def project(g, actor):
    fields = "id tracking_id original_text language status processing_status category priority created due level version estimate restricted incident resolved asset"
    if actor.role != "citizen":
        fields += " officer policy_version"
    data = {k: g[k] for k in fields.split()}
    if actor.role == "citizen":
        data.update(estimate=None, incident=None)
    if actor.role != "citizen" and g["intake"]:
        data["extracted"] = {
            k: g["intake"].get(k)
            for k in (
                "category",
                "severity",
                "sentiment",
                "method",
                "urgency",
                "affected",
                "confidence",
                "missing",
                "conflict",
                "language",
                "identity_hidden",
                "sensitive",
            )
        }
        if not g["identity_hidden"]:
            data["extracted"]["taluka"] = g["intake"].get("taluka")
    if actor.role != "citizen" and g["identity_hidden"]:
        data.update(
            original_text="[Protected identity · review category and request clarification]",
            asset=None,
        )
    return data


def submit(s, user, body, key, draft=None):
    from app.modules.common import check_member

    check_member(s, user)
    from app.catalog import current

    if not draft:
        check(not key.startswith("draft:"), "Reserved key", 422)
        read_master(s, user.org)
        check(not current(s, user.org), "Review and confirm a draft first", 422)
    else:
        key = "draft:" + str(draft["id"])
    user.require("citizen")
    h = sha256(body.model_dump_json().encode()).hexdigest()
    o, u = user.org, user.uid
    lock(s, f"submit:{o}:{u}:{key}")
    old = s.one(
        "select hash,gid from idempotency_keys where org=:o and uid=:u and key=:key",
        o=o,
        u=u,
        key=key,
    )
    if old:
        check(old["hash"] == h, "Use a new submission key")
        return project(get(s, user, old["gid"]), user)
    analysis = draft["analysis"] if draft else {}
    hidden = bool(analysis.get("identity_hidden") or (draft and not analysis.get("category")))
    restricted = (
        body.sensitive
        or sensitive(body.text)
        or hidden
        or bool(analysis.get("sensitive"))
        or bool(draft and current(s, o) and not analysis.get("category"))
    )
    tracking = f"GRV-{datetime.now(UTC).year}-{uuid4().hex[:12].upper()}"
    g = s.one(
        """insert into grievances(org,tracking_id,citizen,original_text,language,restricted,asset,processing_status)
        values(:o,:t,:u,:text,:l,:r,:asset,:p) returning *""",
        o=o,
        t=tracking,
        u=u,
        text=body.text,
        l=body.language_hint,
        r=restricted,
        asset=body.asset,
        p="QUEUED" if settings.ai_enabled else "MANUAL_REQUIRED",
    )
    i = g["id"]
    if draft:
        s.run("update drafts set gid=:i where org=:o and id=:d", i=i, o=o, d=draft["id"])
        g = s.one(
            "update grievances set intake=cast(:a as jsonb),identity_hidden=:h,trace_id=:d where org=:o and id=:i returning *",
            i=i,
            o=o,
            d=draft["id"],
            a=json.dumps(analysis),
            h=hidden,
        )
    if body.incident_location:
        s.run(
            """insert into grievance_locations(org,gid,point,accuracy,source,address)
         values(:o,:i,ST_SetSRID(ST_MakePoint(:longitude,:latitude),4326),:accuracy_meters,:source,:address)""",
            o=o,
            i=i,
            **body.incident_location.model_dump(),
        )
    for aid in body.attachment_ids:
        file = s.one(
            """update attachments set gid=:i where org=:o and owner_id=:u and id=:a and verified and gid is null returning *""",
            o=o,
            i=i,
            u=u,
            a=aid,
        )
        check(file, "Invalid attachment", 422)
        if file["mime"].startswith("audio"):
            check(body.transcript_confirmed, "Confirm the transcript", 422)
    s.run("insert into idempotency_keys values(:o,:u,:key,:h,:i)", o=o, u=u, key=key, h=h, i=i)
    history(s, g, u)
    if analysis.get("classifier") and analysis.get("method") in ("provider", "semantic"):
        audit(
            s,
            o,
            i,
            "intake.classified",
            decision_actor="AI_SYSTEM",
            agent="intake",
            model=analysis["classifier"],
            confidence=analysis["confidence"],
            reason="Confirmed draft classification by " + analysis["method"],
            category=None if restricted else analysis.get("category"),
            trace=g["trace_id"],
        )
    if analysis.get("category"):
        from app.catalog import rules
        from app.modules.live_policy import bind

        m = rules(s, o)[analysis["category"]]
        if m:
            fields = {f["field_id"] for f in m.get("questions", [])}
            check(body.policy_answers.keys() <= fields, "Unexpected policy answer", 422)
            g = bind(s, g, m, body.policy_answers)
    if settings.ai_enabled and not g["policy_pending"]:
        emit(s, o, i, "analyze", version=1)
    s.commit()
    return project(g, user)


def service_correction(s, g):
    """Recheck only an initial, undecided review hidden solely for a missing service."""
    from app.ai.intake import Turn, intake
    from app.catalog import rules
    from app.modules.schemas import Submit

    old = g["intake"]
    if not (
        settings.ai_enabled
        and g["status"] == "UNDER_REVIEW"
        and g["version"] == 3
        and g["input_version"] == 1
        and g["identity_hidden"]
        and g["restricted"]
        and old
        and old["missing"] == ["category"]
        and not old["category"]
        and not old["sensitive"]
        and not old["identity_hidden"]
        and not old["conflict"]
    ):
        return None
    row = s.one(
        """select d.body from drafts d join human_reviews r using(org,gid)
        where d.org=:o and d.id=:id and d.gid=:g and d.owner_id=:u and d.analysis=cast(:old as jsonb)
        and r.case_version=:v and r.decision is null and r.proposal='null'::jsonb""",
        o=g["org"],
        id=g["trace_id"],
        g=g["id"],
        u=g["citizen"],
        v=g["version"],
        old=json.dumps(old),
    )
    if not row:
        return None
    report = Submit.model_validate(row["body"])
    if report.sensitive or report.text != g["original_text"] or sensitive(report.text):
        return None
    master = rules(s, g["org"])
    if not any(old["taluka"] in item["talukas"] for item in master.values()):
        return None
    # Local matching only. No provider receives data during a preview.
    updated = intake(Turn(report=report, taluka=old["taluka"], affected=old["affected"]), master)
    if (
        updated.method == "local"
        and updated.category
        and not updated.missing
        and not updated.conflict
        and not updated.sensitive
        and not updated.identity_hidden
        and updated.confidence >= settings.match_threshold
    ):
        return updated, master[updated.category]["subcategory"]
    return None


def detail(s, user, gid):
    g = get(s, user, gid)
    data = project(g, user)
    if user.role == "citizen" and (suggestion := service_correction(s, g)):
        analysis, title = suggestion
        data["service_correction"] = {"code": analysis.category, "title": title}
    from app.catalog import rules
    from app.modules.live_policy import public_policy
    from app.modules.policy import for_case

    if g["category"]:
        m = rules(s, user.org).get(g["category"])
        if m and m["version"] == g["policy_version"]:
            data["policy"] = public_policy(for_case(m, g))
            if user.role == "citizen" and m.get("evidence_mode") == "before_after":
                from app.modules.live_policy import needs_photo

                data["policy"]["needs_photo"] = needs_photo(s, g)
            if user.role != "citizen" and not g["identity_hidden"]:
                data["policy"]["answers"] = g["policy_answers"]
    data["human_intervention_required"] = g["human_intervention_required"]
    data["deadlines"] = s.rows(
        """select reason,prior_level,level,prior_due,due,created,intervention
        from deadline_history where org=:o and gid=:i order by created""",
        o=user.org,
        i=gid,
    )
    data["history"] = history_page(s, user, g, 0)
    from app.modules.silence import state

    data["silence"] = state(s, g)
    if user.role != "citizen" and g["identity_hidden"]:
        data.update(location=None, attachments=[], audit=[])
        return data
    data["location"] = s.one(
        """select st_y(point::geometry) latitude,st_x(point::geometry) longitude,address,accuracy from grievance_locations where org=:o and gid=:g""",
        o=user.org,
        g=gid,
    )
    data["attachments"] = s.rows(
        """select a.id,a.mime from attachments a where a.org=:o and a.gid=:g and a.verified
        and (:staff or a.owner_id=:u or not exists(select 1 from evidence_checks e
          where e.org=a.org and e.gid=a.gid and e.attachment=a.id
          and e.decision is distinct from 'approved'))
        order by a.created,a.id""",
        o=user.org,
        g=gid,
        u=user.uid,
        staff=user.role != "citizen",
    )
    if user.role in ("officer", "reviewer", "admin"):
        data["evidence_checks"] = s.rows(
            """select attachment,before_id,version,report,note,created,decision,reason,decided_at
            from evidence_checks where org=:o and gid=:g order by created desc""",
            o=user.org,
            g=gid,
        )
    if user.role in ("admin", "reviewer"):
        data["audit"] = s.rows(
            "select event,actor,actor_type,model,confidence,timestamp,reasoning,created,details from decision_audit where org=:o and target=:g order by id desc limit 30",
            o=user.org,
            g=gid,
        )
    if user.role == "officer" and not g["restricted"] and not g["identity_hidden"]:
        data["work"] = s.one(
            """select
          (select a.details->>'reason' from audit_logs a where a.org=g.org and a.target=g.id and a.event='workflow.assigned' order by a.id desc limit 1) rationale,
          (select a.details->'refs' from audit_logs a where a.org=g.org and a.target=g.id and a.event='workflow.assigned' order by a.id desc limit 1) refs,
          (select case when r.id is not null then 'received' when e.done then 'failed' else 'pending' end
            from outbox_events e left join mock_receipts r on r.id=e.id join grievances target on target.id=e.gid and target.org=e.org
            where e.org=g.org and (target.id=g.id or target.incident=g.incident) and e.payload->'delivery'->>'kind'='WORK_ORDER_CREATED'
            order by e.created desc limit 1) delivery
          from grievances g where g.org=:o and g.id=:g""",
            o=user.org,
            g=gid,
        )
    return data


def timeline(s, user, gid, offset):
    return history_page(s, user, get(s, user, gid), offset)


def history_page(s, user, g, offset):
    rows = s.rows(
        "select status,note,created from status_history where org=:o and gid=:g order by id desc limit 50 offset :n",
        o=user.org,
        g=g["id"],
        n=offset,
    )
    return (
        [dict(r, note="") for r in rows]
        if g["identity_hidden"] and user.role != "citizen"
        else rows
    )


def transition(s, g, status, processing, actor, note=""):
    updated = s.one(
        """update grievances set status=:st,processing_status=:p,version=version+1
    where org=:o and id=:i returning *""",
        st=status,
        p=processing,
        o=g["org"],
        i=g["id"],
    )
    history(s, updated, actor, note)
    return updated


def triage(s, g, actor):
    if g["status"] in ("SUBMITTED", "REOPENED"):
        return transition(s, g, "TRIAGE", g["processing_status"], actor)
    return g


def change(s, user, gid, body):
    from app.modules.common import check_member

    check_member(s, user)
    read_master(s, user.org)
    from app.modules.routing import assign, progress, unlink

    if body.action == "confirm_service":
        user.require("citizen")
        read_master(s, user.org)
        # Match the review decision lock order. A queued human decision wins.
        check(
            s.one(
                """select r.id from human_reviews r join grievances g on g.org=r.org and g.id=r.gid
            where r.org=:o and r.gid=:g and g.citizen=:u and r.decision is null
            and r.case_version=:v for update of r""",
                o=user.org,
                g=gid,
                u=user.uid,
                v=body.version,
            ),
            "Service confirmation unavailable",
        )
    # Lock shared work in category order before any member rows, just like linking.
    if body.action in ("start", "resolve", "unlink"):
        initial = get(s, user, gid)
        if initial["incident"]:
            lock(s, f"{user.org}:{initial['category']}")
    g = get(s, user, gid, True)
    o, u = user.org, user.uid
    a, n = body.action, body.note
    check(g["version"] == body.version, "Refresh this case")
    check(not g["policy_pending"], "Complete the outstanding policy questions")
    st = g["status"]
    manual = "MANUAL_REQUIRED"
    if a in ("assign", "clarify", "retry", "unlink", "proceed"):
        user.require("admin", "reviewer")
        if g["restricted"]:
            user.require("reviewer")
        if a == "unlink":
            unlink(s, g, u)
        elif a == "proceed":
            # Extension 05. A person may stop waiting for a silent citizen and route the
            # case by hand. It needs a written reason and never closes anything.
            check(st == "AWAITING_CLARIFICATION")
            check(n, "Enter a reason", 422)
            if g["officer"]:
                # An overdue waiting case may have been escalated to an owner, who has
                # no legal action on it. Release that slot so it can be routed by hand.
                from app.modules.live_policy import detach

                detach(s, g)
                s.run(
                    "update grievances set officer=null,incident=null where org=:o and id=:i",
                    o=o,
                    i=gid,
                )
            transition(s, g, "TRIAGE", manual, u, n)
        else:
            g = triage(s, g, u)
            check(g["status"] == "TRIAGE")
            if a == "assign":
                check(body.route, "Choose an officer", 422)
                assign(s, g, body.route, user)
            elif a == "retry":
                check(settings.ai_enabled and g["processing_status"] in (manual, "FAILED"))
                g = transition(s, g, "TRIAGE", "QUEUED", u)
                emit(s, o, gid, "analyze", version=g["version"])
            else:
                check(n, "Enter a question", 422)
                transition(s, g, "AWAITING_CLARIFICATION", "WAITING_FOR_INPUT", u, n)
    elif a in ("start", "resolve"):
        user.require("officer")
        progress(s, g, user, body)
    else:
        user.require("citizen")
        if a == "confirm_service":
            suggestion = service_correction(s, g)
            check(suggestion and suggestion[0].category == body.service_code, "Refresh this case")
            updated, _ = suggestion
            s.run(
                """update human_reviews set decision='superseded',version=version+1
                where org=:o and gid=:g and case_version=:v and decision is null""",
                o=o,
                g=gid,
                v=g["version"],
            )
            s.run(
                """update grievances set intake=cast(:d as jsonb),identity_hidden=false,restricted=false
                where org=:o and id=:g""",
                d=updated.model_dump_json(),
                o=o,
                g=gid,
            )
            audit(
                s,
                o,
                gid,
                "service.confirmed",
                u,
                category=updated.category,
                revision=updated.revision,
            )
            from app.catalog import rules
            from app.modules.live_policy import bind

            g = bind(s, get(s, user, gid), rules(s, o)[updated.category], {})
            if not g["policy_pending"]:
                g = transition(s, g, "TRIAGE", "QUEUED", u)
                emit(s, o, gid, "analyze", version=g["version"])
        elif a == "reply":
            check(st == "AWAITING_CLARIFICATION" and n)
            if g["officer"]:
                from app.modules.live_policy import detach

                detach(s, g)
            s.run(
                "update grievances set officer=null,incident=null,input_version=input_version+1,restricted=restricted or :r,identity_hidden=identity_hidden or :r where org=:o and id=:i",
                r=sensitive(n),
                o=o,
                i=gid,
            )
            g = transition(s, g, "TRIAGE", "QUEUED" if settings.ai_enabled else manual, u, n)
            if settings.ai_enabled:
                emit(s, o, gid, "analyze", version=g["version"])
        elif a == "feedback":
            check(st in ("RESOLVED", "CLOSED") and body.score)
            s.run(
                "insert into feedback(org,gid,score,note,resolution_version) values(:o,:i,:score,:n,:v) on conflict(org,gid) do update set score=:score,note=:n,resolution_version=:v",
                o=o,
                i=gid,
                n=n,
                score=body.score,
                v=g["version"] - int(st == "CLOSED"),
            )
            audit(s, o, gid, "feedback", u)
        elif a == "close":
            from app.modules.task_gate import has_open_required_tasks

            check(st == "RESOLVED")
            check(not has_open_required_tasks(s, o, gid), "Required tasks are still open")
            g = transition(s, g, "CLOSED", "SUCCEEDED", u)
        else:
            check(a == "reopen" and st in ("RESOLVED", "CLOSED") and n)
            from app.modules.ladder import advance

            g = advance(s, g, dispute=n, actor=u)
    if a in ("close", "reopen") or (a == "feedback" and st == "CLOSED"):
        from app.ai.learning import reconcile

        reconcile(s, g)
    s.commit()
    return project(get(s, user, gid), user)
