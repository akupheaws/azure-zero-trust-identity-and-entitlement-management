# How an Azure Reader Inherited Subscription Owner Through Two Entra Groups

*Building a Zero Trust access review with Python, Azure RBAC and Privileged Identity Management*

By Dieudonne Akuphe

If I removed Alex Morgan’s Reader assignment, would Alex lose access to the orders resource group?

I built a synthetic Azure environment in JSON to test that question. Alex had one direct assignment. It looked reasonable for an engineer who needed to inspect an application. But a second path led all the way to subscription Owner. Removing Reader would leave the broader grant intact.

That is the problem I wanted my cloud infrastructure entitlement management project to solve. A reviewer needs to see how a person acquired a role, how far the role reaches and who else depends on the same grant.

![Azure Zero Trust identity and entitlement management architecture](../architecture/azure-identity.png)

*Architecture by Dieudonne Akuphe. The first row follows a privileged access request. The second traces how GitHub authenticates. The third shows how the collector produces the review.*

## Start with the assignment ID

I modeled the relationships between assignments, groups and principals. When an assignment points to a group, the analyzer walks its members and preserves each step. Here are the two paths I found for Alex.

```text
A2  Reader on the orders resource group
    Alex Morgan

A1  Owner on the subscription
    Platform engineers → On-call → Alex Morgan
```

Azure RBAC assignments at subscription scope flow down to resource groups. In this example the orders group sits inside that subscription. The two grants can coexist, and the narrower Reader grant does nothing to limit Owner.

I tested the decision by removing A2 from a copy of the fixture and repeating the analysis. The Owner path survived. When I looked for every row with the same assignment ID, I found another person.

```text
A1  Owner on the subscription
    Platform engineers → Sam Dean
```

Sam’s account was disabled. I kept the path visible because the group membership was still present. That gives an offboarding reviewer something specific to check without claiming Sam could sign in.

![One shared assignment and the paths that survive each decision](../architecture/assignment-impact.png)

*The blue arrows trace the Owner assignment through two groups. The green arrow follows the direct Reader grant.*

Now the remediation decision changes. Deleting A1 would affect everyone relying on Platform engineers. I would first ask the group owner which operations require elevation, check for other affected members and test a narrower replacement with an independent approver.

## Keep two clocks for privileged access

Jo Lee’s test case caught a different mistake. At noon UTC on April 1, an active Contributor assignment had expired exactly one second earlier. Jo’s eligibility continued until April 20.

```text
11:59:59 UTC    Active Contributor ends
12:00:00 UTC    Review snapshot
April 20        Eligibility ends
```

A report that counted both records as active would overstate current privilege. I used the snapshot timestamp to exclude expired assignments and kept eligible access in its own dashboard view.

I also designed a separate Terraform pilot for people who occasionally need write access. An operator receives 30 days of Contributor eligibility in a dedicated resource group. Activation requires MFA, a ticket, a justification and approval. The maximum activation lasts one hour.

Contributor is still a powerful role. The pilot limits its scope and duration. A production review would also examine which operations the team needs and whether a narrower role can support them. The pilot does not change A1 automatically.

## Collect evidence without giving the reviewer write access

The Python collector uses Azure Resource Graph for assignments and role definitions, the Azure Resource Manager API for activation and eligibility schedules, and Microsoft Graph for directory relationships and service principal metadata.

The key to matching a schedule was the origin assignment ID. Two grants with the same role name could have different scopes or expiry dates. I checked the principal, role ID and scope before attaching a current schedule. If two current schedules pointed to one assignment, I flagged the conflict and left the end time unverified.

Subscription Reader does not grant directory access. I kept Microsoft Graph consent separate so a directory administrator can evaluate the permissions independently. The optional GitHub Actions workflow uses federated authentication and a managed identity in a separate security resource group. An operator with Contributor on the pilot group therefore gains no rights over that identity through the pilot assignment.

I restricted live collection to a private repository. Group membership, disabled accounts and credential expiry dates are sensitive even when the report contains no passwords. The public repository contains only synthetic evidence.

## Reproduce the result

I used Python 3.12 and the standard library. These commands reproduce the demo without an Azure account.

```sh
git clone https://github.com/akupheaws/azure-zero-trust-identity-and-entitlement-management.git
cd azure-zero-trust-identity-and-entitlement-management
python -m ciem.review demo/snapshot.json out
python -m unittest discover -s tests -v
```

Open **out/index.html** and select active access. Look for Alex’s two paths, then switch to eligible access to find Jo. The JSON report preserves the IDs needed to tie the findings back to the source.

The dashboard lets you repeat the removal experiment without editing JSON. Keep **All states** selected and preview removing **A2 · Reader**. The table focuses on Alex and shows the surviving Owner grant. Now preview removing **A1 · Owner**. The preview counts two affected subjects. Only Alex’s Reader grant remains in that view. The cards above the table preserve the original totals for comparison.

The run produced **four active paths and one eligible path**. The two highest-priority rows traced back to A1. A separate alert identified a service principal password expiring in eight days. That finding belongs with the application owner, who can verify dependencies and rotate the credential safely.

## What the evidence supports

I validated the logic with 25 Python tests and seven Terraform mock plans. Those checks cover cases including nested membership, expired activation, incomplete responses and an invalid approver configuration. I used synthetic identities and mocked cloud responses. A live deployment would require independent verification of directory consent, policy enforcement and audit events.

There are limits even with live data. Azure Resource Graph may lag a recent change. A missing end time does not prove a grant is permanent. Deny assignments, conditions and inherited rights above the subscription can change an authorization decision. I surface those limitations alongside the evidence.

The most useful question from this project was simple. **If I remove this assignment, who loses access and who keeps it?** For Alex, removing the obvious assignment would leave the greatest risk untouched. Preserving the path made that visible before anyone changed a permission.

[Source code and dashboard](https://github.com/akupheaws/azure-zero-trust-identity-and-entitlement-management) · [Operator runbook](https://github.com/akupheaws/azure-zero-trust-identity-and-entitlement-management/blob/main/docs/runbook.md) · [Portfolio](https://akuphecloud.com)
