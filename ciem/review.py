"""Build an explainable review queue from normalized Azure access evidence."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from .dashboard import dashboard
from pathlib import Path


def instant(value):
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("An explicit time zone is required")
    return t.astimezone(timezone.utc)


def review(snapshot):
    now = instant(snapshot["as_of"])
    subjects = snapshot["principals"]
    warnings = set(snapshot.get("gaps", []))
    rows = []
    credentials = []
    expanded = 0

    def paths(key, parents=()):
        nonlocal expanded
        expanded += 1
        if expanded > 50000:
            raise ValueError("Group path limit exceeded. Partition the review.")
        if key in parents:
            warnings.add("Group cycle at " + key)
            return
        path = parents + (key,)
        principal = subjects.get(key, {})
        if principal.get("type") == "Group":
            if not principal.get("members"):
                warnings.add("Empty or unreadable group " + key)
                yield path
            for member in sorted(set(principal.get("members", []))):
                yield from paths(member, path)
        else:
            if not principal.get("name"):
                warnings.add("Unresolved principal " + key)
            yield path

    seen = set()
    for grant in snapshot["grants"]:
        if not grant["id"] or grant["id"].lower() in seen:
            raise ValueError("Missing or duplicate assignment ID")
        seen.add(grant["id"].lower())
        if grant.get("start") and grant.get("end") and instant(grant["start"]) >= instant(grant["end"]):
            raise ValueError("Assignment start must precede end")
        if grant.get("start") and instant(grant["start"]) > now:
            continue
        if grant.get("end") and instant(grant["end"]) <= now:
            continue
        if grant["state"] not in ("eligible", "active"):
            raise ValueError("Invalid assignment state")
        for path in paths(grant["principal"]):
            person = subjects.get(path[-1], {})
            reasons = []
            eligible = grant["state"] == "eligible"
            if eligible:
                reasons.append("Eligible only")
            elif not grant.get("end"):
                reasons.append("No verified end time")
            if person.get("enabled") is False:
                reasons.append("Disabled identity")
            if person.get("type") in (None, "Unknown", "Group"):
                reasons.append("Check membership or identity")
            if len(path) > 1:
                reasons.append("Via group")
            if grant.get("condition"):
                reasons.append("Conditional grant")
            broad = "/resourcegroups/" not in grant["scope"].lower()
            if broad:
                reasons.append("Broad scope")
            privileged = grant["role"] in {"Owner", "User Access Administrator",
                                           "Role Based Access Control Administrator", "Contributor"}
            if grant.get("custom"):
                reasons.append("Inspect custom permissions")
            if not eligible and privileged and (broad or not grant.get("end")):
                priority = "P1"
            elif privileged or grant.get("custom") or person.get("enabled") is False or not person.get("name"):
                priority = "P2"
            else:
                priority = "P3"
            rows.append(dict(grant, path=list(path), subject=path[-1], priority=priority,
                             display=" → ".join(subjects.get(k, {}).get("name") or k for k in path),
                             reasons=reasons))

    for key, person in subjects.items():
        for secret in person.get("passwords", []):
            end = instant(secret["expires"])
            if end <= now + timedelta(days=30):
                credentials.append(dict(principal=key, name=person.get("name") or key,
                                        expires=end.isoformat(), key_id=secret["id"],
                                        status="expired" if end <= now else "expires within 30 days"))
    # A shared grant can create multiple paths to the same principal.
    by_id = {}
    for row in rows:
        group = by_id.setdefault(row["id"], {"paths": 0, "subjects": set()})
        group["paths"] += 1
        group["subjects"].add(row["subject"])
    assignments = {key: dict(paths=item["paths"], subjects=sorted(item["subjects"]))
                   for key, item in sorted(by_id.items())}
    return dict(as_of=snapshot["as_of"], assignments=assignments, gaps=sorted(warnings), credentials=credentials,
                rows=sorted(rows, key=lambda r: (r["priority"], r["display"], r["id"])))


def save(snapshot, output):
    data = review(snapshot)
    output.mkdir(parents=True, exist_ok=True)
    (output/"review.json").write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    (output/"index.html").write_text(dashboard(data), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    save(json.loads(args.snapshot.read_text(encoding="utf-8")), args.output)
