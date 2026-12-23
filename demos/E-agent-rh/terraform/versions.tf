terraform {
  required_version = ">= 1.9.0"

  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 5.6" }
  }

  # Même stockage d'état que la plateforme, une clé à part (prepare.ps1) :
  #   terraform init -backend-config=../../../terraform/backend.hcl -backend-config="key=demos/<équipe>-rh.tfstate"
  backend "azurerm" {}
}
