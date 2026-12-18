"""Read Azure public cloud metadata with a pre-authenticated Azure CLI session."""
import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener, Request
from uuid import UUID

from .review import instant, save

ARM = "https://management.azure.com"
GRAPH = "https://graph.microsoft.com"
QUERY = """authorizationresources
| where type in~ ('microsoft.authorization/roleassignments','microsoft.authorization/roledefinitions')
| project id, name, type, properties"""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Azure:
    def __init__(self, subscription):
        self.subscription = str(UUID(subscription))
        self.tokens = {}

    def request(self, url, body=None):
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in (ARM, GRAPH):
            raise ValueError("Unexpected API host")
        if origin not in self.tokens:
            self.tokens[origin] = subprocess.check_output([
                "az", "account", "get-access-token", "--subscription", self.subscription,
                "--resource", origin + "/", "--query", "accessToken", "-o", "tsv"
            ], text=True).strip()
        request = Request(url, headers={"Authorization": "Bearer " + self.tokens[origin],
                                       "Content-Type": "application/json"},
                          data=None if body is None else json.dumps(body).encode())
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            return json.load(response)

    def pages(self, url):
        seen = set()
        while url:
            if url in seen:
                raise ValueError("Repeated page")
            seen.add(url)
            page = self.request(url)
            yield from page["value"]
            url = page.get("@odata.nextLink") or page.get("nextLink")

    def resources(self):
        options = {"resultFormat": "objectArray", "$top": 1000}
        seen = set()
        while True:
            page = self.request(ARM+"/providers/Microsoft.ResourceGraph/resources?api-version=2022-10-01",
                                {"subscriptions": [self.subscription], "query": QUERY, "options": options})
            yield from page["data"]
            token = page.get("$skipToken")
            if not token:
                if str(page.get("resultTruncated")).lower() == "true":
                    raise ValueError("Truncated Resource Graph result")
                break
            if token in seen:
                raise ValueError("Repeated Resource Graph page")
            seen.add(token)
            options["$skipToken"] = token


def principal(api, key, kind, subjects, gaps):
    if key in subjects:
        return
    routes = {"Group": "groups", "User": "users", "ServicePrincipal": "servicePrincipals"}
    if kind not in routes:
        subjects[key] = {"type": "Unknown"}
        gaps.append("Unsupported principal type " + str(kind))
        return
    url = GRAPH + "/v1.0/" + routes[kind] + "/" + str(UUID(key))
    fields = {"User": ",accountEnabled", "ServicePrincipal": ",accountEnabled,passwordCredentials"}
    info = api.request(url + "?$select=id,displayName" + fields.get(kind, ""))
    item = subjects[key] = dict(name=info.get("displayName"), type=kind, enabled=info.get("accountEnabled"))
    if kind == "Group":
        item["members"] = []
        for m in api.pages(url + "/members?$select=id"):
            member = m["id"].lower()
            item["members"].append(member)
            subtype = m.get("@odata.type", "").split(".")[-1]
            principal(api, member, subtype[:1].upper()+subtype[1:], subjects, gaps)
    if kind == "ServicePrincipal":
        item["passwords"] = [{"id": p["keyId"], "expires": p["endDateTime"]}
                             for p in info.get("passwordCredentials", []) if p.get("endDateTime")]


def assignment_windows(records, observed, gaps):
    """Only current and unambiguous schedule evidence can supply a grant end."""
    windows = {}
    for record in records:
        p = record["properties"]
        origin = p.get("originRoleAssignmentId")
        if not origin:
            continue
        if p.get("startDateTime") and instant(p["startDateTime"]) > observed:
            continue
        if p.get("endDateTime") and instant(p["endDateTime"]) <= observed:
            continue
        key = origin.lower()
        if key in windows:
            gaps.append("Multiple current schedules for " + key)
            windows[key] = None
        else:
            windows[key] = record
    return windows


def attach_window(grant, record, gaps):
    if not record:
        return
    p = record["properties"]
    if (p["principalId"].lower() != grant["principal"]
            or p["scope"].lower() != grant["scope"].lower()
            or p["roleDefinitionId"].split("/")[-1].lower() != grant["role_id"]):
        gaps.append("Schedule mismatch for " + grant["id"])
        return
    grant.update(schedule_id=record["id"], start=p.get("startDateTime"),
                 end=p.get("endDateTime"))


def collect(api):
    scope = "/subscriptions/" + api.subscription
    prefix = ARM + scope + "/providers/Microsoft.Authorization/"
    objects = list(api.resources())
    roles = {r["name"].lower(): r["properties"] for r in objects
             if r["type"].lower().endswith("/roledefinitions")}
    grants, subjects = [], {}
    gaps = ["One subscription. Ancestor grants, deny assignments and actual usage require separate review.",
            "Graph v1.0 group membership may omit service principals. App registration secrets are excluded."]
    observed = datetime.now(timezone.utc)
    windows = assignment_windows(
        api.pages(prefix+"roleAssignmentScheduleInstances?api-version=2020-10-01"), observed, gaps)
    for state, records in [
        ("active", (r for r in objects if r["type"].lower().endswith("/roleassignments"))),
        ("eligible", api.pages(prefix+"roleEligibilityScheduleInstances?api-version=2020-10-01"))
    ]:
        for record in records:
            p = record["properties"]
            grant_scope = p["scope"].lower()
            if grant_scope != scope and not grant_scope.startswith(scope+"/"):
                continue
            role_id = p["roleDefinitionId"].split("/")[-1].lower()
            role = roles.get(role_id, {})
            if not role:
                gaps.append("Unresolved role " + role_id)
            key = p["principalId"].lower()
            principal(api, key, p.get("principalType"), subjects, gaps)
            grants.append(dict(id=record["id"], principal=key, scope=p["scope"], state=state,
                               role=role.get("roleName", role_id), role_id=role_id,
                               custom=role.get("type") != "BuiltInRole", condition=p.get("condition"),
                               start=p.get("startDateTime"), end=p.get("endDateTime")))
            if state == "active":
                attach_window(grants[-1], windows.get(record["id"].lower()), gaps)
    return dict(as_of=observed.isoformat(), grants=grants, principals=subjects, gaps=gaps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("subscription")
    args = parser.parse_args()
    save(collect(Azure(args.subscription)), Path("out"))
