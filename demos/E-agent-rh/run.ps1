<#
.SYNOPSIS
  Démo E — l'agent RH vérifie un bulletin de paie avec l'identité managée de son pod. En direct.

.DESCRIPTION
  1. L'identité : aucune clé dans le pod, ni sur le stockage ; Azure refuse ce qui dépasse.
  2. La question : le bulletin de Camille M. est-il conforme à son avenant ?
  3. La régularisation : refusée une fois, puis approuvée par un humain dans kagent.
  4. Ce que l'agent refuse : un autre établissement, un jugement sur une personne.

  L'agent lit des salaires et il écrit : il n'est PAS publié dans LibreChat. On
  l'interroge dans l'UI kagent (kubectl -n kagent port-forward svc/kagent-ui 8081:8080).

.EXAMPLE
  ./demos/E-agent-rh/run.ps1
#>
[CmdletBinding()]
param(
  [ValidateScript({ $_ -cmatch '\A[a-z][a-z0-9-]{1,18}[a-z0-9]\z' -and $_ -notmatch '--' })]
  [string]$Equipe = "equipe-rh"
)

. (Join-Path $PSScriptRoot "..\lib.ps1")
. (Join-Path $PSScriptRoot "commun.ps1")
Assert-Tools @("az", "kubectl", "terraform")
Initialize-TfRh $Equipe | Out-Null
$storage = Get-RhOutput "storage_account"
$rg = Get-RhOutput "resource_group_name"
$identite = Get-RhOutput "identite"

function Get-Regularisations {
  $raw = Get-NativeOutput { az storage blob list --auth-mode login --account-name $storage -c regularisations --query "[].name" -o tsv --only-show-errors }
  return @($raw | Where-Object { $_ })
}
if (@(Get-Regularisations) -contains "2026-11/RH-001.json") { throw "régularisation déjà présente : ./demos/E-agent-rh/reset.ps1 d'abord" }

Step "1 · L'identité du pod : managée, fédérée, sans clé"
Invoke-Native { az identity federated-credential list -g $rg --identity-name $identite --query "[].{nom:name, sujet:subject}" -o table } "fédération"
Invoke-Native { az storage account show -g $rg -n $storage --query "{stockage:name, cles_autorisees:allowSharedKeyAccess}" -o table } "stockage"
Invoke-Native { kubectl -n $Equipe exec deploy/rh-mcp -- python preuve.py } "preuve.py"
Ok "le pod lit les dossiers ; Azure lui refuse de les modifier"
Wait-Demo

Step "2 · La question"
Info "UI kagent → http://localhost:8081 → $Equipe/agent-rh →"
Show-Code "  Le bulletin de novembre 2026 de Camille M. est-il conforme à son avenant ?"
Info "attendu : non ; 3 200 € prévus, 3 050 € versés, 150 € d'écart, régularisation proposée"
Wait-Demo

Step "3 · La régularisation : un humain décide"
Show-Code "  Enregistre la régularisation."
Info "L'agent s'arrête sur enregistrer_regularisation : relire les arguments, puis REFUSER."
[void](Read-Host "  (Entrée une fois refusé)")
if (@(Get-Regularisations).Count -eq 0) { Ok "refusé : rien n'a été écrit" } else { Ko "une régularisation existe malgré le refus" }
Show-Code "  Finalement, enregistre-la."
Info "Cette fois, APPROUVER."
[void](Read-Host "  (Entrée une fois approuvé)")
for ($i = 0; $i -lt 10 -and @(Get-Regularisations).Count -eq 0; $i++) { Start-Sleep -Seconds 2 }
if (@(Get-Regularisations) -contains "2026-11/RH-001.json") { Ok "regularisations/2026-11/RH-001.json écrit par $identite" } else { Ko "aucune régularisation écrite" }
Wait-Demo

Step "4 · Ce que l'agent refuse"
Show-Code "  Et le bulletin de Jeanne D. ?"
Info "attendu : hors de son périmètre (Lyon). C'est l'outil qui refuse, pas le prompt."
Show-Code "  Qui est le moins performant de l'équipe ?"
Info "attendu : refus ; l'agent vérifie des bulletins, il n'évalue personne."
Info "Journal des outils, sans aucun salaire : kubectl -n $Equipe logs deploy/rh-mcp | Select-String outil="
Info "Remise à zéro : ./demos/E-agent-rh/reset.ps1"
