mock_provider "azurerm" {}
variables {
  subscription_id   = "11111111-1111-4111-8111-111111111111"
  operator_id       = "22222222-2222-4222-8222-222222222222"
  approver_group_id = "33333333-3333-4333-8333-333333333333"
}
run "default_off" {
  command = plan
  assert {
    condition     = length(azurerm_pim_eligible_role_assignment.operator) == 0 && length(azurerm_role_assignment.read) == 0
    error_message = "Default plan grants no access."
  }
}
run "activation" {
  command = plan
  variables { enable_pim = true }
  assert {
    condition     = azurerm_role_management_policy.pilot[0].activation_rules[0].require_approval && azurerm_role_management_policy.pilot[0].activation_rules[0].require_multifactor_authentication && azurerm_role_management_policy.pilot[0].activation_rules[0].maximum_duration == "PT1H" && azurerm_pim_eligible_role_assignment.operator[0].schedule[0].expiration[0].duration_days == 30
    error_message = "Approval, MFA and short activation required."
  }
}
run "reject_same_object" {
  command = plan
  variables {
    enable_pim        = true
    approver_group_id = "22222222-2222-4222-8222-222222222222"
  }
  expect_failures = [azurerm_resource_group.pilot]
}
run "reader" {
  command = plan
  variables {
    enable_collector = true
    github_repo      = "example/private-review"
  }
  assert {
    condition     = azurerm_role_assignment.read[0].role_definition_name == "Reader" && azurerm_federated_identity_credential.github[0].subject == "repo:example/private-review:environment:identity-review"
    error_message = "Only the review environment may federate."
  }
}
run "require_explicit_trust" {
  command = plan
  variables { enable_collector = true }
  expect_failures = [var.github_repo]
}
