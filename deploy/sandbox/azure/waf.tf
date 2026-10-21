################################################################################
# Front Door (Standard) + WAF policy in front of the target app.
# Standard = custom rules only (~USD 35/month); set frontdoor_sku = Premium_AzureFrontDoor
# to add the managed DRS 2.1 + bot rule sets. WAF logs flow to the workspace in
# AzureDiagnostics mode, where kql/frontdoor_waf.kql turns them into SecurityAlert rows.
################################################################################

resource "azurerm_cdn_frontdoor_profile" "sb" {
  name                = "${local.name}-fd"
  resource_group_name = azurerm_resource_group.sb.name
  sku_name            = var.frontdoor_sku
  tags                = local.tags
}

resource "azurerm_cdn_frontdoor_endpoint" "target" {
  name                     = "${local.name}-target-${random_string.suffix.result}"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.sb.id
  tags                     = local.tags
}

resource "azurerm_cdn_frontdoor_origin_group" "target" {
  name                     = "target-app"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.sb.id

  load_balancing {
    sample_size                 = 4
    successful_samples_required = 2
  }

  health_probe {
    interval_in_seconds = 100
    path                = "/"
    protocol            = "Http"
    request_type        = "GET"
  }
}

resource "azurerm_cdn_frontdoor_origin" "target" {
  name                           = "juice-shop"
  cdn_frontdoor_origin_group_id  = azurerm_cdn_frontdoor_origin_group.target.id
  enabled                        = true
  host_name                      = azurerm_public_ip.target.ip_address
  origin_host_header             = azurerm_public_ip.target.ip_address
  http_port                      = 3000
  https_port                     = 443
  priority                       = 1
  weight                         = 1000
  certificate_name_check_enabled = false
}

resource "azurerm_cdn_frontdoor_route" "target" {
  name                          = "default"
  cdn_frontdoor_endpoint_id     = azurerm_cdn_frontdoor_endpoint.target.id
  cdn_frontdoor_origin_group_id = azurerm_cdn_frontdoor_origin_group.target.id
  cdn_frontdoor_origin_ids      = [azurerm_cdn_frontdoor_origin.target.id]
  supported_protocols           = ["Http", "Https"]
  patterns_to_match             = ["/*"]
  forwarding_protocol           = "HttpOnly"
  link_to_default_domain        = true
  https_redirect_enabled        = false
}

# WAF policy names: letters and digits only.
resource "azurerm_cdn_frontdoor_firewall_policy" "sb" {
  name                = "${replace(local.name, "-", "")}waf"
  resource_group_name = azurerm_resource_group.sb.name
  sku_name            = azurerm_cdn_frontdoor_profile.sb.sku_name
  enabled             = true
  mode                = "Prevention"
  tags                = local.tags

  # Rate limit — the "throttle" action AEGIS can flip live first.
  custom_rule {
    name                           = "RateLimitPerClient"
    enabled                        = true
    priority                       = 1
    rate_limit_duration_in_minutes = 1
    rate_limit_threshold           = 300
    type                           = "RateLimitRule"
    action                         = "Block"

    match_condition {
      match_variable     = "RequestUri"
      operator           = "RegEx"
      negation_condition = false
      match_values       = [".*"]
    }
  }

  # Cheap signatures so the Standard SKU still produces WAF events for nuclei / ZAP traffic.
  custom_rule {
    name     = "SqliTokens"
    enabled  = true
    priority = 10
    type     = "MatchRule"
    action   = "Block"

    match_condition {
      match_variable     = "RequestUri"
      operator           = "RegEx"
      negation_condition = false
      match_values       = ["(?i)(union[%20+ ]+select|or[%20+ ]+1=1|sleep\\(|benchmark\\(|information_schema|'--|%27--)"]
    }
  }

  custom_rule {
    name     = "SqliQueryString"
    enabled  = true
    priority = 11
    type     = "MatchRule"
    action   = "Block"

    match_condition {
      match_variable     = "QueryString"
      operator           = "RegEx"
      negation_condition = false
      match_values       = ["(?i)(union[%20+ ]+select|or[%20+ ]+1=1|sleep\\(|benchmark\\(|information_schema|'--|%27--)"]
    }
  }

  custom_rule {
    name     = "XssTokens"
    enabled  = true
    priority = 20
    type     = "MatchRule"
    action   = "Block"

    match_condition {
      match_variable     = "QueryString"
      operator           = "RegEx"
      negation_condition = false
      match_values       = ["(?i)(<script|javascript:|onerror=|onload=|%3cscript)"]
    }
  }

  custom_rule {
    name     = "PathTraversal"
    enabled  = true
    priority = 30
    type     = "MatchRule"
    action   = "Block"

    match_condition {
      match_variable     = "RequestUri"
      operator           = "RegEx"
      negation_condition = false
      match_values       = ["(\\.\\./|%2e%2e%2f|/etc/passwd|/proc/self)"]
    }
  }

  # AEGIS "block" lands here: the future Front Door connector appends client IPs to this rule.
  custom_rule {
    name     = "AegisBlocklist"
    enabled  = true
    priority = 40
    type     = "MatchRule"
    action   = "Block"

    match_condition {
      match_variable     = "RemoteAddr"
      operator           = "IPMatch"
      negation_condition = false
      match_values       = ["192.0.2.1/32"] # TEST-NET placeholder; never matches real traffic
    }
  }

  dynamic "managed_rule" {
    for_each = var.frontdoor_sku == "Premium_AzureFrontDoor" ? [1] : []
    content {
      type    = "Microsoft_DefaultRuleSet"
      version = "2.1"
      action  = "Block"
    }
  }

  dynamic "managed_rule" {
    for_each = var.frontdoor_sku == "Premium_AzureFrontDoor" ? [1] : []
    content {
      type    = "Microsoft_BotManagerRuleSet"
      version = "1.0"
      action  = "Block"
    }
  }
}

resource "azurerm_cdn_frontdoor_security_policy" "sb" {
  name                     = "${local.name}-waf-link"
  cdn_frontdoor_profile_id = azurerm_cdn_frontdoor_profile.sb.id

  security_policies {
    firewall {
      cdn_frontdoor_firewall_policy_id = azurerm_cdn_frontdoor_firewall_policy.sb.id

      association {
        domain {
          cdn_frontdoor_domain_id = azurerm_cdn_frontdoor_endpoint.target.id
        }
        patterns_to_match = ["/*"]
      }
    }
  }
}

resource "azurerm_monitor_diagnostic_setting" "frontdoor" {
  name                           = "${local.name}-fd-diag"
  target_resource_id             = azurerm_cdn_frontdoor_profile.sb.id
  log_analytics_workspace_id     = azurerm_log_analytics_workspace.sb.id
  log_analytics_destination_type = "AzureDiagnostics"

  enabled_log {
    category = "FrontDoorWebApplicationFirewallLog"
  }

  enabled_log {
    category = "FrontDoorAccessLog"
  }

  metric {
    category = "AllMetrics"
    enabled  = false
  }
}
