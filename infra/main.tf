terraform {
  required_version = ">= 1.9"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
  }
}
variable "subscription_id" { type = string }
provider "azurerm" {
  features {}
  subscription_id                 = var.subscription_id
  resource_provider_registrations = "none"
}
variable "location" { default = "eastus" }
variable "enable_pim" { default = false }
variable "operator_id" { default = "" }
variable "approver_group_id" { default = "" }
variable "enable_collector" { default = false }
variable "github_repo" {
  default = ""
  validation {
    condition     = !var.enable_collector || can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repo))
    error_message = "Use an exact owner/repository pair."
  }
}
locals {
  subscription = "/subscriptions/${var.subscription_id}"
  contributor  = "${local.subscription}/providers/Microsoft.Authorization/roleDefinitions/b24988ac-6180-42a0-ab88-20f7382dd24c"
  uuid         = "^[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}$"
}
resource "azurerm_resource_group" "pilot" {
  name     = "rg-identity-review-pilot"
  location = var.location
  tags     = { purpose = "identity-review", environment = "sandbox" }
  lifecycle {
    precondition {
      condition     = !var.enable_pim || (can(regex(local.uuid, var.operator_id)) && can(regex(local.uuid, var.approver_group_id)) && lower(var.operator_id) != lower(var.approver_group_id))
      error_message = "PIM needs distinct operator and approver group object IDs."
    }
  }
}
resource "azurerm_role_management_policy" "pilot" {
  count              = var.enable_pim ? 1 : 0
  scope              = azurerm_resource_group.pilot.id
  role_definition_id = local.contributor
  activation_rules {
    maximum_duration                   = "PT1H"
    require_approval                   = true
    require_multifactor_authentication = true
    require_justification              = true
    require_ticket_info                = true
    approval_stage {
      primary_approver {
        object_id = var.approver_group_id
        type      = "Group"
      }
    }
  }
  eligible_assignment_rules {
    expiration_required = true
    expire_after        = "P90D"
  }
}
resource "azurerm_pim_eligible_role_assignment" "operator" {
  count              = var.enable_pim ? 1 : 0
  scope              = azurerm_resource_group.pilot.id
  role_definition_id = local.contributor
  principal_id       = var.operator_id
  justification      = "Time-bound access to the identity review sandbox"
  schedule {
    expiration { duration_days = 30 }
  }
  depends_on = [azurerm_role_management_policy.pilot]
}
# Keep the collector outside the operator's Contributor scope.
resource "azurerm_resource_group" "security" {
  count    = var.enable_collector ? 1 : 0
  name     = "rg-identity-review-security"
  location = var.location
}
resource "azurerm_user_assigned_identity" "reader" {
  count               = var.enable_collector ? 1 : 0
  name                = "id-identity-review"
  location            = var.location
  resource_group_name = azurerm_resource_group.security[0].name
}
resource "azurerm_federated_identity_credential" "github" {
  count                     = var.enable_collector ? 1 : 0
  name                      = "review-environment"
  user_assigned_identity_id = azurerm_user_assigned_identity.reader[0].id
  issuer                    = "https://token.actions.githubusercontent.com"
  subject                   = "repo:${var.github_repo}:environment:identity-review"
  audience                  = ["api://AzureADTokenExchange"]
}
resource "azurerm_role_assignment" "read" {
  count                = var.enable_collector ? 1 : 0
  scope                = local.subscription
  role_definition_name = "Reader"
  principal_id         = azurerm_user_assigned_identity.reader[0].principal_id
  principal_type       = "ServicePrincipal"
}
output "collector_client_id" { value = try(azurerm_user_assigned_identity.reader[0].client_id, null) }
