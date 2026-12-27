"""Offline diagnostic on synthetic data. No provider calls or database writes."""

import json
from collections import Counter

from app.ai.classification import suggest
from app.ai.intake import Turn, clean, intake
from app.catalog import read
from app.modules.common import mask, sensitive
from app.modules.schemas import Submit


def evaluate():
    revision, depts, master, history = read()
    for m in master.values():
        m.update(revision=revision, talukas=depts[m["responsible_department_id"]]["talukas"])
    references = []
    for row in history.values():
        tag = row["category_id"]
        if (
            row.get("hours")
            and row["status"] in ("Closed", "Resolved")
            and not any(x["sensitive"] or x["identity_hiding"] for x in [row, master[tag]])
            and not sensitive(row["complaint_text"] + row["resolution_text"])
        ):
            references.append((tag, mask(row["complaint_text"])))
    counts = Counter()
    for row in history.values():
        expected = row["category_id"]
        rule = master[expected]
        text = row["complaint_text"]
        d = intake(Turn(report=Submit(text=text)), master)
        category = d.category
        if category:
            counts["label"] += 1
        if not (category or d.identity_hidden or d.sensitive):
            # Exclude the query and all other records with identical masked text.
            query = mask(text)
            category = suggest(clean(text), ((k, t) for k, t in references if t != query))
        counts["rows"] += 1
        counts[
            "correct" if category == expected else "abstained" if not category else "incorrect"
        ] += 1
        if rule["sensitive"] or rule["identity_hiding"]:
            counts["protected"] += 1
            counts["screened" if d.identity_hidden or d.sensitive else "unrecognized"] += 1
        elif d.identity_hidden or d.sensitive:
            counts["routine_flagged"] += 1
    print(json.dumps(counts))


if __name__ == "__main__":
    evaluate()
