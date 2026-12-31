"""Only an operator-supplied answer may propose resolution for an information request."""

from app.core.config import settings


def verified_answer(s, g, category, version):
    key = {"o": g["org"], "i": g["id"], "v": version, "c": category}
    if g["restricted"] or g["identity_hidden"] or g["input_version"] != 1:
        return None
    record = s.one(
        """select answer from verified_answers where org=:o and gid=:i and category=:c
        and version=:v and input_version=1 and source='authorized_status_lookup'
        and length(trim(answer))>0""",
        **key,
    )
    if record:
        return record["answer"], False
    if settings.app_env != "demo" or not settings.demo_status_register:
        return None
    # Only explicitly provisioned synthetic report + asset pairs can match.
    # Never infer a real-world status from past cases or accept a citizen's answer.
    item = settings.demo_status_register.get(g["asset"])
    if (
        not item
        or item.category != category
        or item.question != g["original_text"]
        or item.taluka != (g["intake"] or {}).get("taluka")
        or not s.one(
            """select 1 from catalogs c join master m using(org,revision)
            where c.org=:o and c.active and c.generation=1 and m.code=:c and m.version=:v
            and not exists (select 1 from attachments where org=:o and gid=:i)
            and not exists (select 1 from grievance_locations where org=:o and gid=:i)""",
            **key,
        )
    ):
        return None
    return "Synthetic demonstration register · " + item.answer, True
