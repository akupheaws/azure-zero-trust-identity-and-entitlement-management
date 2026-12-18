# Architecture and security decisions

[System and evidence views in Lucidchart](https://lucid.app/lucidchart/71548a4c-62f6-4fb9-94e5-c69c50f151c8/edit) · [Runbook](runbook.md) · [Source code](../ciem/)

![Azure tenant, pilot and collector trust boundaries](../architecture/azure-identity.png)

## Two independent workflows

**Privileged access.** The operator requests activation in Microsoft Entra PIM. PIM evaluates activation requirements and routes approval to a group. The diagram shows the logical review sequence. Terraform limits the assignment to Contributor on the pilot resource group. Eligibility lasts 30 days and activation lasts up to one hour. The 90-day policy cap limits future eligibility assignments. Existing subscription grants can bypass this control. The pilot never removes those grants.

**Evidence collection.** A reviewer runs a workflow on main in a private GitHub repository. GitHub issues an OIDC token scoped to the identity-review environment. Entra checks the issuer, audience and subject against a federated credential on a user-assigned managed identity. Azure CLI uses the resulting session to request API tokens. A GitHub-hosted runner processes the data. The optional Terraform plan creates the identity, federation and Reader assignment. Directory consent, workflow approval rules and log ingestion require separate administration.

East US stores resource group metadata by default. The setting does not constrain Entra ID, the runner or artifacts to East US. Organizations with residency requirements must assess each location separately.

| Evidence source | Fields used | Incomplete evidence |
|---|---|---|
| Azure Resource Graph | Active RBAC assignments, role definitions, scope, conditions | Unresolved roles are flagged. Indexing delays can hide changes. |
| ARM assignment schedules | Origin assignment, principal, scope, role ID, time window | Missing linkage leaves expiry unknown. Conflicting current schedules produce a coverage warning. |
| ARM eligibility schedules | Eligible grants and start/end times | Eligibility does not establish activation. |
| Microsoft Graph | Group members, account state, service principal password metadata | Hidden membership and limited properties can hide paths. Graph v1.0 can omit service principals in groups. |

The read spans multiple API calls. The collector timestamps the review after the Resource Graph query and before schedule and directory reads. Changes during that interval can produce inconsistent results. Confirm sensitive findings with a fresh read. Authoritative sources include the [assignment schedule API](https://learn.microsoft.com/en-us/rest/api/authorization/role-assignment-schedule-instances/list-for-scope?view=rest-authorization-2020-10-01) and [eligibility schedule API](https://learn.microsoft.com/en-us/rest/api/authorization/role-eligibility-schedule-instances/list-for-scope?view=rest-authorization-2020-10-01).

## From evidence to a decision

![Two paths from A1 and a separate direct Reader grant](../architecture/assignment-impact.png)

The analyzer accepts timezone-aware timestamps and uses the interval **start ≤ snapshot < end**. An active assignment receives a schedule window only if there is a single current origin match and its principal, role and scope agree. An old schedule cannot suppress a current Resource Graph record. Check schedule status and actual activation separately before relying on the end time.

Every expanded path keeps the assignment ID and ordered object IDs. Distinct routes to one person remain visible. The assignments index counts paths and deduplicates their endpoints, including unresolved objects. These are review subjects, which can include disabled accounts and empty groups. A cycle stops that branch and adds a gap. More than 50,000 expansion visits abort the review.

| Priority | Rule in order | First action |
|---|---|---|
| P1 | Active Owner, Contributor, User Access Administrator or Role Based Access Control Administrator at broad scope or without a verified end | Verify scope, time limit, purpose and all affected subjects |
| P2 | Remaining listed roles, custom roles, disabled accounts or missing names | Inspect actual permissions and identity ownership |
| P3 | Other paths | Sample for business need and validate resource-specific permissions |

Priorities are triage heuristics. They do not evaluate data-plane rights or custom role actions. For instance, a P3 data role could still expose sensitive storage. Credential expiry is a separate queue with an inclusive 30-day lookahead.

## Security boundaries and failure modes

| Risk | Control | Residual risk and owner |
|---|---|---|
| Operator changes the collector | Separate security resource group | Platform team checks inherited elevation and group overlap |
| Untrusted workflow obtains a token | Exact environment subject, pinned action commits, manual dispatch on main | Repository admin must protect the environment and workflow files. The subject alone does not restrict the branch. |
| Reports expose identities | Public demo uses synthetic data. Private artifact retention is one day. The HTML has no external dependencies. | Repository readers can download copies. The data owner restricts access and retention. |
| Stale or incomplete inventory | Repeated pagination and truncated results fail collection. Unresolved identities appear as gaps. | Reviewer verifies successful completion and freshness before using local files. |
| Reviewer removes a shared grant | Local simulation keeps other grants for the affected IDs visible | Change approver checks alternate and inherited rights independently. No revocation API is called. |

The public workflow runs offline tests and mock plans with repository read permission. The private job also needs id-token write to request OIDC authentication. The report-only Conditional Access template and two Sentinel queries are independent examples. Neither workflow turns them on.
