variable "subscription_id" {
  description = "DR Azure subscription ID (personal MS account)."
  type        = string
  default     = "4fe20df0-cc99-44c1-83a8-ad9c1afc2eba"
}

variable "tenant_id" {
  description = "Tenant of the DR subscription."
  type        = string
  default     = "msb80live.onmicrosoft.com"
}

variable "resource_group" {
  description = "Resource group that holds all DR infra. Must already exist."
  type        = string
  default     = "AEGIS"
}

variable "location" {
  description = "Azure region for DR resources."
  type        = string
  default     = "westindia"
}

variable "vm_name" {
  description = "DR VM name."
  type        = string
  default     = "vm-dr-mirofish"
}

variable "vm_size" {
  description = "DR VM size. B2s matches primary (test-mode); upgrade to B4ms during active DR."
  type        = string
  default     = "Standard_B2s"
}

variable "admin_username" {
  description = "DR VM SSH admin username."
  type        = string
  default     = "azureuser"
}

variable "admin_ssh_public_key" {
  description = "SSH public key for DR VM login. Leave empty to skip SSH setup (use Serial Console)."
  type        = string
  default     = ""
}

variable "docker_image_tag" {
  description = "ACP dashboard image tag to pull on the DR VM."
  type        = string
  default     = "acpgovernance/acp:scope-d-v49"
}

variable "domain_dashboard" {
  description = "Primary dashboard domain served by this platform."
  type        = string
  default     = "dashboard.acpgovernance.com"
}

variable "domain_loan" {
  description = "Loan app domain."
  type        = string
  default     = "loan.acpgovernance.com"
}

variable "tags" {
  description = "Tags applied to every resource for cost/ownership tracking."
  type        = map(string)
  default = {
    project     = "acp-governance"
    environment = "dr"
    owner       = "mahendra"
    managed_by  = "terraform"
  }
}
