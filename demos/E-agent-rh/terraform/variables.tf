variable "equipe" {
  description = "Équipe « Agent Ready » qui héberge l'agent : son namespace existe déjà."
  type        = string
  default     = "equipe-rh"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,18}[a-z0-9]$", var.equipe)) && !strcontains(var.equipe, "--")
    error_message = "3 à 20 caractères, minuscules, chiffres et tirets, pas de « -- » (même règle que terraform/teams)."
  }
}

variable "plateforme" {
  description = "Sorties non sensibles de la plateforme : terraform output -json plateforme_pour_equipes (TF_VAR_plateforme, posée par prepare.ps1)."
  type = object({
    subscription_id           = string
    tenant_id                 = string
    location                  = string
    teams_resource_group_name = string
    aks_oidc_issuer_url       = string
  })
}

variable "presentateur_type" {
  description = "Type du compte qui lance l'apply et dépose les données fictives : User (poste) ou ServicePrincipal (CI)."
  type        = string
  default     = "User"

  validation {
    condition     = contains(["User", "ServicePrincipal"], var.presentateur_type)
    error_message = "User ou ServicePrincipal."
  }
}
