# Azure Zero Trust identity and entitlement management

[![Identity controls](https://github.com/akupheaws/azure-zero-trust-identity-and-entitlement-management/actions/workflows/verify.yml/badge.svg)](https://github.com/akupheaws/azure-zero-trust-identity-and-entitlement-management/actions/workflows/verify.yml)

**Who has a path to subscription Owner, and which assignment explains it?** I built a Python access review tool and a Terraform pilot for just-in-time access with Microsoft Entra Privileged Identity Management (PIM).

[Architecture and security decisions](docs/architecture.md) · [Technical article](docs/article.md) · [Operator runbook](docs/runbook.md) · [Sample evidence](demo/review.json) · [Dashboard source](demo/index.html)

![Tenant services, Azure subscription, federated collection and review outputs](architecture/azure-identity.png)

[Open both pages in Lucidchart](https://lucid.app/lucidchart/71548a4c-62f6-4fb9-94e5-c69c50f151c8/edit) · [Download the synthetic dashboard](https://raw.githubusercontent.com/akupheaws/azure-zero-trust-identity-and-entitlement-management/main/demo/index.html) and open the saved HTML locally.

Entra services operate across the tenant. East US is the default resource group location. Azure RBAC scope determines which resources an assignment covers. The optional collector uses a separate security resource group outside the pilot operator's Contributor scope.

## Why review the grant behind each path?

Two urgent paths came from a single subscription-level grant. Removing Alex’s direct Reader assignment left the inherited Owner path intact in the simulation.

![Owner assignment impact for Alex and Sam](architecture/assignment-impact.png)

## Reproduce the review offline

Run from the repository root with Python 3.12. The demo needs no packages or cloud credentials.

```sh
python -m ciem.review demo/snapshot.json out
python -m unittest discover -s tests -v
```

Open **out/index.html** locally and compare active and eligible rows. Use **out/review.json** for the assignment IDs, paths, reasons and collection gaps. The committed demo uses fictional identities and a fixed observation time of April 1, 2026 at noon UTC.

### Try both decisions

1. Leave **All states** selected. Choose **A2 · Reader** in the preview. Alex still has an Owner path through two groups.
2. Choose **A1 · Owner**. Two paths disappear and Alex retains Reader. Sam has no other recorded path. The table shows only the remaining paths for affected subjects.
3. Return to **Original inventory** and select **Eligible only**. Jo’s activation has expired while eligibility continues.

The cards always describe the original snapshot. Previews filter the local display. They never write to Azure.

| Evidence | Interpretation | Review decision |
|---|---|---|
| A1 → Platform engineers → On-call → Alex Morgan | Subscription Owner through nested membership | Confirm which on-call tasks require elevated access |
| A1 → Platform engineers → Sam Dean | Disabled account remains on the same grant path | Verify offboarding with the group owner |
| A2 → Alex Morgan | Direct Reader on a resource group | Preserve justified read access during review |
| A3 → Jo Lee | Eligible Contributor | Check the activation policy separately |
| A4 → Inventory sync | Custom role and a password expiring in eight days | Inspect role actions and coordinate credential rotation |

The review produced **four active paths, one eligible path and one credential alert**. Two P1 paths share assignment A1. Removing A1 affects the entire group. The expired activation A5 contributes no current path.

## How the controls fit together

- [Collector](ciem/collect.py) reads Azure Resource Graph, ARM assignment and eligibility schedules and Microsoft Graph for one subscription. It uses Azure CLI authentication.
- [Analyzer](ciem/review.py) expands group paths and flags review priorities. Active Owner, Contributor, User Access Administrator and Role Based Access Control Administrator grants get P1 at subscription scope or when the end time cannot be verified. Missing end data alone cannot establish permanence.
- [Terraform](infra/main.tf) creates an isolated pilot resource group by default. Optional PIM grants 30 days of eligibility with a one-hour activation cap, MFA, justification, ticket and approval. Optional GitHub federation enables read-only collection.
- [Conditional Access](policies/report-only.json) is a separate report-only template. [Sentinel queries](detections/) support follow-up in an existing workspace.
- [Public CI](.github/workflows/verify.yml) checks reproducibility and mocked Terraform plans. [Live collection](.github/workflows/review.yml) is manual and restricted to private repositories on main.

## Verify the infrastructure

```sh
terraform -chdir=infra init -backend=false -lockfile=readonly
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra validate
terraform -chdir=infra test
```

The suite includes 25 Python tests and seven Terraform plan tests. Tested with Terraform 1.12.2, a mocked AzureRM provider and synthetic or mocked API data. No live tenant deployment was performed. The reports inventory grant paths. Effective authorization also depends on conditions, deny assignments, inherited rights and resource-specific controls. The analyzer never revokes permissions. See the [runbook](docs/runbook.md) for permissions, known gaps and rollback.
