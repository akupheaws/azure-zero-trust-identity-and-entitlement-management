# Operator runbook

[System architecture and evidence rules](architecture.md) · [Synthetic example](../demo/review.json)

## Run a scoped review

1. Obtain approval for one Azure public cloud subscription and its directory. Record tenant, subscription, reviewer, evidence retention and ticket. Use an isolated, encrypted workspace. Never commit live snapshots, Terraform state, reports or tokens.
2. Confirm subscription Reader or equivalent RBAC and schedule read permissions. Microsoft Graph permissions are separate. Review GroupMember.Read.All, User.Read.All and Application.Read.All with the directory administrator. For managed identity, these are application permissions requiring administrative assignment. For interactive Azure CLI use, confirm the client and signed-in user can read the necessary properties. Hidden memberships may require Member.Read.Hidden. Document exclusions if access is withheld.
3. Use a fresh checkout or archive earlier output securely before running. A failed collection can leave old reports on disk.

```sh
az login --tenant "$TENANT_ID"
az account set --subscription "$SUBSCRIPTION_ID"
az account show --query '{tenant:tenantId,subscription:id}'
python -m ciem.collect "$SUBSCRIPTION_ID"
```

4. Check the exit status, as_of timestamp and gaps in out/review.json. Compare one known direct assignment, nested membership and eligibility with Azure IAM and Entra. Stop on missing pages, permission failures or unexplained differences. Resource Graph can lag recent changes. Repeat after propagation. Large directories may encounter throttling or token expiry. The implementation has no automatic retry or checkpoint.
5. Group rows by assignment ID. Validate inherited rights above the subscription, deny assignments, role conditions, custom Actions and DataActions, and any PIM activation expiry independently. Graph v1.0 may omit service principals from group membership. This inventory excludes app registration secrets, directory roles and usage history. Disabled accounts can retain assignments. A credential expiry alert alone says nothing about current use.
6. Record owner, purpose, affected subjects, decision, approver, expiry and rollback in the ticket. For a shared grant, test a scoped replacement first. Have a separately authorized administrator make the approved change and repeat the review. Compare assignment IDs and paths, check unrelated users and attach redacted evidence. Escalate unexpected access loss and restore the approved previous configuration if required.

## Validate a proposed removal

Open the HTML locally. Set **All states** and choose the assignment ID in the preview. The table keeps other paths ending at the affected object IDs. An empty table means only that no other path in the snapshot passed those filters. Check the original JSON for conditions, disabled accounts, duplicate names and collection gaps.

| Ticket field | Example from the synthetic case |
|---|---|
| Evidence | A1, subscription Owner, two paths, two subjects |
| Proposed action | Hold removal pending group owner review |
| Reason | A2 removal leaves Owner. A1 removal also affects Sam. |
| Validation | Confirm all required tasks using scoped access, verify offboarding and test emergency recovery |
| Rollback owner | Authorized RBAC administrator with recorded previous role, principal, scope and conditions |

### Troubleshooting

- **Graph 403** — Confirm the tenant, delegated or application context and consent. Do not grant subscription Owner to fix directory access.
- **ARM 403** — Check role assignment, role definition, assignment schedule instance and eligibility schedule instance read rights at subscription scope.
- **Schedule mismatch** — Compare the origin assignment ID, principal, role and scope in ARM. Repeat the read after propagation. Keep the end time unverified until reconciled.
- **No artifact** — Confirm a private repository, main branch, environment approval, matching OIDC subject and successful collection. Reports expire after one day.
- **Duplicate IDs or repeated pages** — Stop and investigate source pagination or merged snapshots. Never silently drop duplicate records.

## Isolated PIM pilot

Use a sandbox subscription with required providers registered, PIM licensing, appropriate resource creation and role administration rights, and protected Terraform state. Confirm the two named resource groups do not already exist. Use the Terraform verification commands in the README first.

```sh
export TF_VAR_subscription_id="$SUBSCRIPTION_ID"
export TF_VAR_operator_id="$OPERATOR_OBJECT_ID"
export TF_VAR_approver_group_id="$APPROVER_GROUP_ID"
terraform -chdir=infra plan -var=enable_pim=true -out=pilot.tfplan
terraform -chdir=infra show pilot.tfplan
```

Apply only a reviewed plan with `terraform -chdir=infra apply pilot.tfplan`. Keep the same input flags for subsequent plans. Check that the operator is outside the approver group, including nested membership. Distinct IDs alone cannot prove separation. Check existing broad grants that could bypass the pilot. The role policy affects Contributor at this scope. It allows eligibility up to 90 days and the assignment requests 30 days.

Request activation with MFA, justification and ticket. Confirm an independent reviewer can reject it. Approve a separate test request, verify a harmless sandbox write and confirm access ends after at most one hour, allowing for token and permission propagation. Record timestamps and correlation IDs. Never test with an emergency account.

## Optional private workflow

Use a controlled private copy. Protect main, restrict workflow edits and configure required reviewers and a main-only deployment rule on the identity-review environment before adding trust. Confirm the GitHub OIDC subject matches the Terraform subject exactly, including any organization-specific subject format. Add `-var=enable_collector=true -var=github_repo=OWNER/PRIVATE_REPO` to the plan alongside any PIM inputs. Inspect the subscription Reader grant and federated credential. Apply only after review.

Set AZURE_CLIENT_ID from collector_client_id, AZURE_TENANT_ID and AZURE_SUBSCRIPTION_ID as environment variables in GitHub Actions. Arrange approved Graph permissions separately. Dispatch Private subscription review from main. Anyone with artifact access may see identity data. Restrict repository readership and delete evidence after review. Artifact retention is set to one day.

## Monitoring and cleanup

Replace both placeholders in the Conditional Access template and exclude all designated emergency accounts. Keep report-only mode, check sign-in logs and the What If tool, and review lockout risk independently before enforcement. The template and Sentinel queries are not deployed by Terraform. Connect AzureActivity and AuditLogs to a workspace before running the KQL. Compare known events with the results and adjust for tenant logging coverage.

Check PIM and Conditional Access licensing, log ingestion, retention and runner costs. To retire the pilot, disable workflow dispatch, remove separately granted Graph permissions and any manual test policy, and verify no unrelated workloads exist in either resource group. Review a destroy plan with the same variables before applying it. Verify removal of eligibility, federation and Reader access. Check role policy settings separately and restore the approved baseline where needed.

## Microsoft references

- [Azure RBAC scope](https://learn.microsoft.com/azure/role-based-access-control/scope-overview)
- [PIM settings for Azure resources](https://learn.microsoft.com/entra/id-governance/privileged-identity-management/pim-resource-roles-configure-role-settings)
- [Graph group members and limitations](https://learn.microsoft.com/graph/api/group-list-members?view=graph-rest-1.0)
- [Report-only Conditional Access](https://learn.microsoft.com/entra/identity/conditional-access/concept-conditional-access-report-only)
