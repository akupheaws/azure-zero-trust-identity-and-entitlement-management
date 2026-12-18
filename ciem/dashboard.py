"""Render standalone evidence. Never interpolate directory data into JavaScript."""
from html import escape
from pathlib import Path
from string import Template


def h(value):
    return escape(str(value), quote=True)


def render_row(row):
    grant = h(row["id"])
    subject = h(row["subject"])
    state = h(row["state"])
    priority = h(row["priority"])
    details = [
        ("Assignment", grant), ("Subject", subject), ("Schedule", h(row.get("schedule_id") or "Unlinked")),
        ("Start", h(row.get("start") or "Unknown")), ("End", h(row.get("end") or "Unknown")),
        ("Condition", h(row.get("condition") or "None recorded")),
    ]
    evidence = "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in details)
    return f"""<tr data-id="{grant}" data-state="{state}" data-subject="{subject}">
    <td><span class="{priority}">{priority}</span></td>
    <td><b>{h(row['display'])}</b><small>{state} · {grant}</small></td>
    <td>{h(row['role'])}<small>{h(row['scope'])}</small></td>
    <td>{h(' · '.join(row['reasons']) or 'Routine review')}
    <details><summary>Evidence</summary><dl>{evidence}</dl></details></td></tr>"""


def dashboard(data):
    rows = data["rows"]
    roles = {r["id"]: r["role"] for r in rows}
    cards = [("Active paths", sum(r["state"] == "active" for r in rows)),
             ("Eligible paths", sum(r["state"] == "eligible" for r in rows)),
             ("P1 paths", sum(r["priority"] == "P1" for r in rows)),
             ("P1 assignments", len({r["id"] for r in rows if r["priority"] == "P1"})),
             ("Credential alerts", len(data["credentials"]))]
    return Template(Path(__file__).with_name("report.html").read_text(encoding="utf-8")).substitute(
        timestamp=h(data["as_of"]),
        cards="".join(f"<div>{label}<strong>{count}</strong></div>" for label, count in cards),
        options="".join(f'<option value="{h(key)}">{h(key)} · {h(roles[key])}</option>'
                        for key in data["assignments"]),
        rows="".join(map(render_row, rows)),
        alerts="".join(f"<li>{h(a['name'])} · {h(a['status'])} · {h(a['expires'])} · {h(a['key_id'])}</li>"
                       for a in data["credentials"]) or "<li>No recorded alerts</li>",
        gaps="".join(f"<li>{h(g)}</li>" for g in data["gaps"]) or "<li>No recorded gaps</li>",
    )
