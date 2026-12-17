<#
.SYNOPSIS
  Remet la démo E à zéro.

.DESCRIPTION
  Par défaut : efface les régularisations, pour rejouer. -Tout : retire aussi l'agent du
  cluster, puis l'identité et le stockage (terraform destroy, plan affiché, confirmation).
  L'équipe elle-même se supprime avec la démo B.

.EXAMPLE
  ./demos/E-agent-rh/reset.ps1
  ./demos/E-agent-rh/reset.ps1 -Tout
#>
[CmdletBinding()]
param(
  [ValidateScript({ $_ -cmatch '\A[a-z][a-z0-9-]{1,18}[a-z0-9]\z' -and $_ -notmatch '--' })]
  [string]$Equipe = "equipe-rh",
  [switch]$Tout
)

. (Join-Path $PSScriptRoot "..\lib.ps1")
. (Join-Path $PSScriptRoot "commun.ps1")
Assert-Tools @("az", "kubectl", "terraform")
Initialize-TfRh $Equipe

if (-not $Tout) {
  $storage = Get-RhOutput "storage_account"
  Invoke-Native { az storage blob delete-batch --auth-mode login --account-name $storage -s regularisations --only-show-errors -o none } "suppression des régularisations"
  Ok "régularisations effacées ; ouvrir une nouvelle conversation dans kagent"
  return
}

Step "Agent RH : objets Kubernetes"
foreach ($o in @("agent.kagent.dev/agent-rh", "remotemcpserver.kagent.dev/rh-mcp", "modelconfig.kagent.dev/passerelle-rh",
    "deployment/rh-mcp", "service/rh-mcp", "networkpolicy/rh-mcp-entrees", "serviceaccount/rh-mcp")) {
  Invoke-Native { kubectl -n $Equipe delete $o --ignore-not-found } "kubectl delete $o"
}
Step "Identité managée et stockage"
Invoke-Native { terraform "-chdir=$($script:TfRh)" destroy "-var=equipe=$Equipe" } "terraform destroy"
Ok "démo E retirée"
