"""Build an explainable review queue from normalized Azure access evidence."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from html import escape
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

    for grant in snapshot["grants"]:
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
    return dict(as_of=snapshot["as_of"], gaps=sorted(warnings), credentials=credentials,
                rows=sorted(rows, key=lambda r: (r["priority"], r["display"], r["id"])))


def dashboard(data):
    def h(s):
        return escape(str(s))
    cards = [("Active paths", sum(r["state"] == "active" for r in data["rows"])),
             ("Eligible paths", sum(r["state"] == "eligible" for r in data["rows"])),
             ("P1 reviews", sum(r["priority"] == "P1" for r in data["rows"])),
             ("Credential alerts", len(data["credentials"]))]
    summary = "".join(f"<div>{k}<strong>{v}</strong></div>" for k, v in cards)
    body = ""
    for row in data["rows"]:
        body += f"""<tr data-state="{h(row['state'])}"><td><b>{h(row['priority'])}</b></td>
        <td>{h(row['display'])}<small>{h(row['state'])}</small></td>
        <td>{h(row['role'])}<small>{h(row['scope'])}</small></td>
        <td>{h(' · '.join(row['reasons']) or 'Routine review')}
        <details><summary>Evidence</summary>Grant {h(row['id'])}<br>Subject {h(row['subject'])}
        <br>End {h(row.get('end') or 'Unknown')}<br>Condition {h(row.get('condition') or 'None recorded')}</details></td></tr>"""
    gaps = "".join(f"<li>{h(g)}</li>" for g in data["gaps"])
    alerts = "".join(f"<li>{h(s['name'])} · {h(s['status'])} · {h(s['expires'])}</li>"
                     for s in data["credentials"])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>Azure access review</title>
    <style>body{{max-width:1140px;margin:4% auto;padding:0 4%;background:#f4f7fc;color:#133154;font:16px/1.5 system-ui}}
    header,b{{color:#065cac}}header{{font-weight:bold;letter-spacing:2px}}h1{{font-size:36px;margin:10px 0}}
    section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:14px;margin:24px 0}}
    div,article{{background:white;border-radius:10px;padding:18px;overflow:auto}}
    div{{border-top:4px solid #087baf}}div:nth-child(3){{border-color:#cf6026}}strong{{display:block;font-size:32px}}
    table{{width:100%;text-align:left;border-collapse:collapse}}td,th{{padding:12px;border-bottom:1px solid #dde6f0}}
    small,details{{display:block;color:#476387;max-width:320px;overflow-wrap:anywhere}}summary,select{{cursor:pointer}}
    select{{font:inherit;padding:6px}}li{{overflow-wrap:anywhere}}</style>
    <header>MICROSOFT AZURE / IDENTITY GOVERNANCE</header><h1>Who has access?</h1>
    Snapshot {h(data['as_of'])} · Counts represent access paths, not unique people.
    <section>{summary}</section><article><label>Show <select onchange="for(const r of document.querySelectorAll('tbody tr'))r.hidden=this.value!='all'&amp;&amp;this.value!=r.dataset.state">
    <option value="all">All paths</option><option value="active">Active only</option>
    <option value="eligible">Eligible only</option></select></label>
    <table><thead><tr><th>Review</th><th>Access path</th><th>Role and scope</th><th>Reason</th></tr></thead>
    <tbody>{body}</tbody></table></article><h2>Credential alerts</h2><ul>{alerts}</ul>
    <h2>Coverage notes</h2><ul>{gaps}</ul><footer>Dieudonne Akuphe · Review before changing access</footer></html>"""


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
