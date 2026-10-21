variable "subscription_id" {
  description = "Azure subscription for the sandbox. REQUIRED (TF_VAR_subscription_id). Use a separate subscription if you turn on Defender for Servers — that plan is subscription-wide."
  type        = string
}

variable "tenant_id" {
  description = "Azure AD tenant. REQUIRED (TF_VAR_tenant_id)."
  type        = string
}

variable "resource_group" {
  description = "New resource group for the sandbox (created by this module; never reuse AEGIS/RG-ACP-DASHBOARD)."
  type        = string
  default     = "rg-aegis-sandbox"
}

variable "location" {
  description = "Region for the regional resources (Front Door itself is global)."
  type        = string
  default     = "centralindia"
}

variable "prefix" {
  description = "Name prefix for every resource."
  type        = string
  default     = "aegis-sb"
}

variable "admin_cidr" {
  description = "Your public IP in CIDR form (e.g. 203.0.113.7/32). SSH and the dashboard port are open to this range only. REQUIRED."
  type        = string
}

variable "ssh_public_key" {
  description = "OpenSSH public key for `azureuser` on every VM. REQUIRED."
  type        = string
}

variable "soc_vm_size" {
  description = "SOC VM: runs the ACP dashboard containers + the AEGIS agent. B4ms = 4 vCPU / 16 GB, same as prod."
  type        = string
  default     = "Standard_B4ms"
}

variable "target_vm_size" {
  description = "Target app VM (OWASP Juice Shop behind the WAF)."
  type        = string
  default     = "Standard_B1ms"
}

variable "runner_vm_size" {
  description = "Attack-runner VM (nuclei / ZAP / Atomic Red Team)."
  type        = string
  default     = "Standard_B2s"
}

variable "shutdown_time" {
  description = "Daily auto-shutdown for every VM, HHmm in shutdown_timezone. Set to \"\" to disable."
  type        = string
  default     = "2000"
}

variable "shutdown_timezone" {
  description = "Windows-style time zone id for the auto-shutdown schedule."
  type        = string
  default     = "India Standard Time"
}

variable "law_retention_days" {
  description = "Log Analytics retention. 30 is the free-tier minimum."
  type        = number
  default     = 30
}

variable "enable_defender_for_servers" {
  description = "Turn on Defender for Servers P2 (EDR-shaped alerts into Sentinel). SUBSCRIPTION-WIDE: every VM in the subscription is billed (~USD 15/VM/month after the 30-day trial)."
  type        = bool
  default     = false
}

variable "enable_f5" {
  description = "Deploy an F5 BIG-IP VE (BYOL, Marketplace) in front of the target app. Needs F5's 30-day trial key, entered in the BIG-IP UI after boot."
  type        = bool
  default     = false
}

variable "f5_vm_size" {
  description = "BIG-IP VE size (F5 minimum for the all-modules image)."
  type        = string
  default     = "Standard_DS3_v2"
}

variable "frontdoor_sku" {
  description = "Standard_AzureFrontDoor = custom WAF rules only (~USD 35/month). Premium_AzureFrontDoor adds the managed DRS/bot rule sets (~USD 330/month)."
  type        = string
  default     = "Standard_AzureFrontDoor"
}

variable "playbook_actions" {
  description = "One Logic App playbook (HTTP trigger) per AEGIS action type; `<action>.undo` entries become the rollback playbooks."
  type        = list(string)
  default = [
    "isolate", "isolate.undo",
    "lock_account", "lock_account.undo",
    "revoke_sessions",
    "block", "block.undo",
    "kill_process",
    "quarantine_file",
  ]
}

variable "teams_webhook_url" {
  description = "Optional Teams incoming-webhook URL; every playbook run posts its payload there so you can see the 'hands' fire. Empty = playbooks just record the run."
  type        = string
  default     = ""
  sensitive   = true
}

variable "tags" {
  description = "Tags on every resource."
  type        = map(string)
  default = {
    project = "aegis-sandbox"
    owner   = "mahi"
    purpose = "ciso-proof-plan"
  }
}
