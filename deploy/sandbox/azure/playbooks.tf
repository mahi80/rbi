################################################################################
# "Hands": one consumption Logic App per AEGIS action type, HTTP trigger.
#
# aegis.agents.response.connectors.soar.SentinelPlaybookConnector POSTs
#   {"source":"aegis","action","target","reason","idempotency_key","undo_of"}
# to the trigger URL and expects 202 + x-ms-workflow-run-id — exactly what a
# Logic App HTTP trigger returns when the workflow has no Response action.
# `<action>.undo` workflows are the rollback playbooks.
#
# In a bank these playbooks would call Defender / Sophos / Falcon / AD; here they
# record the run (and post to Teams when teams_webhook_url is set) so the receipt
# chain can be proven end to end without touching anything.
################################################################################

locals {
  playbooks = { for a in var.playbook_actions : a => replace(a, ".", "-") }
}

resource "azurerm_logic_app_workflow" "pb" {
  for_each            = local.playbooks
  name                = "${local.name}-pb-${each.value}"
  location            = azurerm_resource_group.sb.location
  resource_group_name = azurerm_resource_group.sb.name
  tags                = merge(local.tags, { aegis_action = each.key })
}

resource "azurerm_logic_app_trigger_http_request" "pb" {
  for_each     = local.playbooks
  name         = "manual"
  logic_app_id = azurerm_logic_app_workflow.pb[each.key].id
  method       = "POST"

  schema = jsonencode({
    type = "object"
    properties = {
      source          = { type = "string" }
      action          = { type = "string" }
      target          = { type = "string" }
      reason          = { type = "string" }
      idempotency_key = { type = "string" }
      undo_of         = { type = "string" }
    }
  })
}

# Record the run: a Compose step keeps the payload in the run history (visible in the portal).
resource "azurerm_logic_app_action_custom" "record" {
  for_each     = local.playbooks
  name         = "RecordRun"
  logic_app_id = azurerm_logic_app_workflow.pb[each.key].id

  body = jsonencode({
    type     = "Compose"
    runAfter = {}
    inputs = {
      playbook        = each.key
      received_at     = "@{utcNow()}"
      action          = "@{triggerBody()?['action']}"
      target          = "@{triggerBody()?['target']}"
      reason          = "@{triggerBody()?['reason']}"
      idempotency_key = "@{triggerBody()?['idempotency_key']}"
      undo_of         = "@{triggerBody()?['undo_of']}"
    }
  })
}

# Optional: make the hands visible — post every run to a Teams channel.
resource "azurerm_logic_app_action_custom" "teams" {
  for_each     = var.teams_webhook_url != "" ? local.playbooks : {}
  name         = "PostToTeams"
  logic_app_id = azurerm_logic_app_workflow.pb[each.key].id

  body = jsonencode({
    type = "Http"
    runAfter = {
      RecordRun = ["Succeeded"]
    }
    inputs = {
      method = "POST"
      uri    = var.teams_webhook_url
      body = {
        text = "AEGIS playbook ${each.key}: @{triggerBody()?['action']} on @{triggerBody()?['target']} — @{triggerBody()?['reason']} (key @{triggerBody()?['idempotency_key']})"
      }
    }
  })

  depends_on = [azurerm_logic_app_action_custom.record]
}
