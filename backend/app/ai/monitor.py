from langgraph.graph import END, START, StateGraph

from app.ai.agents import Context, Plan, PredictiveIntelligence
from app.ai.telemetry import span
from app.modules.common import audit, emit
from app.modules.dispatch import schedule


def monitor(s, g):
    o, i = g["org"], g["id"]
    agent = PredictiveIntelligence()

    def assess(_):
        row = s.one(
            """select count(a.id)::float/p.capacity load from officer_profiles p left join assignments a on a.org=p.org and a.officer=p.uid and a.ended is null where p.org=:o and p.uid=:u group by p.capacity""",
            o=o,
            u=g["officer"],
        )
        forecast = agent.forecast(
            s,
            Context(org=o, gid=i, trace=g["trace_id"], category=g["category"]),
            Plan(priority=g["priority"], workload=row["load"]),
        )
        forecast = agent.at_deadline(forecast, g["sla_hours"], float(g["remaining"]))
        s.run(
            "update grievances set estimate=cast(:e as jsonb),scanned=:stamp where org=:o and id=:i",
            o=o,
            i=i,
            stamp=g["scan_time"],
            e=forecast.model_dump_json(exclude_none=True),
        )
        return {"forecast": forecast}

    def authorize(state):
        return {
            **state,
            "warn": agent.prevent(float(g["elapsed"]), state["forecast"], float(g["remaining"])),
        }

    def act(state):
        if not s.one(
            "insert into escalations(org,gid,level,due) values(:o,:i,0,:due) on conflict do nothing returning gid",
            o=o,
            i=i,
            due=g["due"],
        ):
            return {"result": "previously warned"}
        for recipient in [g["citizen"], g["officer"]]:
            emit(s, o, i, "notify", recipient=recipient, message="SLA_WARNING")
        emit(s, o, i, "notify", role="reviewer", message="SLA_WARNING")
        schedule(s, g, "GRIEVANCE_ESCALATED", 0)
        audit(
            s,
            o,
            i,
            "preventive_warning",
            agent="predictive",
            trace=g["trace_id"],
            reason="Elapsed time, capacity or upper quartile exceeds preventive threshold",
            forecast=state["forecast"].model_dump(),
        )
        return {"result": "warned"}

    graph = StateGraph(dict)
    for name, fn in [("predict", assess), ("policy", authorize), ("action", act)]:
        graph.add_node(name, fn)
    graph.add_edge(START, "predict")
    graph.add_edge("predict", "policy")
    graph.add_conditional_edges("policy", lambda st: "action" if st["warn"] else END)
    graph.add_edge("action", END)
    with span(g["trace_id"], "monitor") as trace:
        trace["result"] = graph.compile().invoke({}).get("result", "watch")
