################################################################################
# Sentinel analytics rules — every vendor feed becomes a SecurityAlert row with
# entities, so AEGIS needs exactly one consumer (aegis.ingest.SentinelConsumer).
# Defender for Servers alerts arrive in SecurityAlert natively (no rule needed).
################################################################################

resource "azurerm_sentinel_alert_rule_scheduled" "frontdoor_waf" {
  name                       = "${local.name}-waf"
  log_analytics_workspace_id = azurerm_sentinel_log_analytics_workspace_onboarding.sb.workspace_id
  display_name               = "AEGIS: Front Door WAF match"
  description                = "One alert per WAF block/log match on the sandbox target app. Entities: client IP, request URL."
  severity                   = "Medium"
  enabled                    = true
  query                      = file("${path.module}/kql/frontdoor_waf.kql")
  query_frequency            = "PT5M"
  query_period               = "PT10M"
  trigger_operator           = "GreaterThan"
  trigger_threshold          = 0
  suppression_enabled        = false
  tactics                    = ["InitialAccess", "Discovery"]

  event_grouping {
    aggregation_method = "AlertPerResult"
  }

  alert_details_override {
    display_name_format  = "WAF {{Action}}: {{Rule}} from {{ClientIp}}"
    description_format   = "{{Vendor}} {{Action}} rule {{Rule}} on {{Host}}{{RequestUri}} (matches: {{Matches}})"
    severity_column_name = "Severity"
  }

  custom_details = {
    vendor   = "Vendor"
    rule     = "Rule"
    action   = "Action"
    tracking = "Tracking"
    policy   = "Policy"
  }

  entity_mapping {
    entity_type = "IP"
    field_mapping {
      identifier  = "Address"
      column_name = "ClientIp"
    }
  }
  entity_mapping {
    entity_type = "URL"
    field_mapping {
      identifier  = "Url"
      column_name = "RequestUri"
    }
  }
  entity_mapping {
    entity_type = "Host"
    field_mapping {
      identifier  = "HostName"
      column_name = "Host"
    }
  }
}

resource "azurerm_sentinel_alert_rule_scheduled" "cef_vendor" {
  name                       = "${local.name}-cef"
  log_analytics_workspace_id = azurerm_sentinel_log_analytics_workspace_onboarding.sb.workspace_id
  display_name               = "AEGIS: vendor CEF event (Zscaler / CrowdStrike / Imperva / F5)"
  description                = "High-severity or enforcement CEF events from vendor appliances forwarded to the SOC VM. Entities: source IP, host, account, URL."
  severity                   = "Medium"
  enabled                    = true
  query                      = file("${path.module}/kql/cef_vendor.kql")
  query_frequency            = "PT5M"
  query_period               = "PT10M"
  trigger_operator           = "GreaterThan"
  trigger_threshold          = 0
  suppression_enabled        = false
  tactics                    = ["Execution", "CommandAndControl", "Exfiltration"]

  event_grouping {
    aggregation_method = "AlertPerResult"
  }

  alert_details_override {
    display_name_format  = "{{Vendor}} {{Activity}} ({{Action}})"
    description_format   = "{{Product}} event {{EventId}}: {{Detail}}"
    severity_column_name = "Severity"
  }

  custom_details = {
    vendor   = "Vendor"
    product  = "Product"
    event_id = "EventId"
    action   = "Action"
  }

  entity_mapping {
    entity_type = "IP"
    field_mapping {
      identifier  = "Address"
      column_name = "SourceIp"
    }
  }
  entity_mapping {
    entity_type = "Host"
    field_mapping {
      identifier  = "HostName"
      column_name = "Host"
    }
  }
  entity_mapping {
    entity_type = "Account"
    field_mapping {
      identifier  = "Name"
      column_name = "Account"
    }
  }
  entity_mapping {
    entity_type = "URL"
    field_mapping {
      identifier  = "Url"
      column_name = "Url"
    }
  }
}

resource "azurerm_sentinel_alert_rule_scheduled" "sophos" {
  name                       = "${local.name}-sophos"
  log_analytics_workspace_id = azurerm_sentinel_log_analytics_workspace_onboarding.sb.workspace_id
  display_name               = "AEGIS: Sophos Central detection"
  description                = "Sophos Central threat / isolation events from the content-hub connector. Entities: host, account."
  severity                   = "Medium"
  enabled                    = false # enable after the Sophos connector has synced and the table names are confirmed
  query                      = file("${path.module}/kql/sophos.kql")
  query_frequency            = "PT5M"
  query_period               = "PT10M"
  trigger_operator           = "GreaterThan"
  trigger_threshold          = 0
  suppression_enabled        = false
  tactics                    = ["Execution", "Persistence"]

  event_grouping {
    aggregation_method = "AlertPerResult"
  }

  alert_details_override {
    display_name_format  = "Sophos {{EventType}} on {{Host}}"
    description_format   = "{{Description}}"
    severity_column_name = "Severity"
  }

  custom_details = {
    vendor     = "Vendor"
    event_type = "EventType"
  }

  entity_mapping {
    entity_type = "Host"
    field_mapping {
      identifier  = "HostName"
      column_name = "Host"
    }
  }
  entity_mapping {
    entity_type = "Account"
    field_mapping {
      identifier  = "Name"
      column_name = "Account"
    }
  }
}
