<#
.SYNOPSIS
  Démo E, une fois : l'agent RH, son identité managée et ses données fictives.

.DESCRIPTION
  Prérequis : l'équipe existe déjà (« Agent Ready », démo B) : son namespace, ses
  NetworkPolicies et sa clé de passerelle viennent de là. Vous êtes Owner.

  1. Vérifie l'équipe.
  2. Terraform : identité managée fédérée au ServiceAccount rh-mcp, stockage sans clé,
     un rôle par conteneur. Le plan est affiché, rien n'est créé sans votre « oui ».
  3. Construit l'image dans Azure (az acr build : pas de Docker sur le poste).
  4. Dépose les données fictives.
  5. Applique les manifestes avec votre contexte kubectl (admin).

.EXAMPLE
  ./demos/E-agent-rh/prepare.ps1
  ./demos/E-agent-rh/prepare.ps1 -Equipe equipe-rh
#>
[CmdletBinding()]
param(
  [ValidateScript({ $_ -cmatch '\A[a-z][a-z0-9-]{1,18}[a-z0-9]\z' -and $_ -notmatch '--' })]
  [string]$Equipe = "equipe-rh"
)

. (Join-Path $PSScriptRoot "..\lib.ps1")
. (Join-Path $PSScriptRoot "commun.ps1")
Assert-Tools @("az", "kubectl", "terraform")

Step "1 · L'équipe $Equipe existe"
if (-not (Test-Native { kubectl -n $Equipe get secret gateway-key })) {
  throw "namespace $Equipe ou Secret gateway-key absent. D'abord : gh workflow run agent-ready.yml -f equipe=$Equipe -f action=apply (démo B), puis approuver."
}
if (-not (Test-Native { kubectl -n $Equipe get networkpolicy equipe-sorties })) {
  throw "NetworkPolicy equipe-sorties absente dans $Equipe : relancer Agent Ready (terraform/teams à jour)."
}
Ok "namespace, clé de passerelle et NetworkPolicy présents"

Step "2 · Identité managée et stockage (Terraform)"
Initialize-TfRh $Equipe
$plan = Join-Path ([IO.Path]::GetTempPath()) "agent-rh-$Equipe.tfplan"
Invoke-Native { terraform "-chdir=$($script:TfRh)" plan -input=false "-var=equipe=$Equipe" "-out=$plan" } "terraform plan"
if ((Read-Host "Appliquer ce plan ? (oui/non)") -notin @("oui", "o")) { Remove-Item $plan; throw "Arrêt demandé." }
try { Invoke-Native { terraform "-chdir=$($script:TfRh)" apply -input=false $plan } "terraform apply" }
finally { Remove-Item $plan -ErrorAction SilentlyContinue }
$clientId = Get-RhOutput "client_id"
$storage = Get-RhOutput "storage_account"
Ok "identité $(Get-RhOutput 'identite') · stockage $storage"

Step "3 · Image rh-mcp (az acr build)"
$acr = Get-TfOutput "acr_name"
$mcpDir = Join-Path $PSScriptRoot "mcp"
$tag = Get-TagMcp $mcpDir   # empreinte du code : même code, même tag ; code changé, pod remplacé
if (Test-Native { az acr repository show --name $acr --image "$Equipe/rh-mcp:$tag" }) {
  Ok "déjà construite : $Equipe/rh-mcp:$tag"
} else {
  Invoke-Native { az acr build --registry $acr --image "$Equipe/rh-mcp:$tag" $mcpDir } "az acr build"
}

Step "4 · Données fictives dans $storage/dossiers-rh"
$envoye = $false
for ($i = 1; $i -le 12 -and -not $envoye; $i++) {
  $envoye = Test-Native { az storage blob upload-batch --auth-mode login --account-name $storage -d dossiers-rh -s (Join-Path $PSScriptRoot "donnees") --pattern "*.json" --overwrite --only-show-errors -o none }
  if (-not $envoye) { Info "rôle pas encore actif ($i/12), nouvel essai dans 20 s"; Start-Sleep -Seconds 20 }
}
if (-not $envoye) { throw "écriture refusée sur $storage/dossiers-rh" }
Ok "six salariés inventés, un bulletin chacun"

Step "5 · Manifestes dans $Equipe"
$valeurs = @{
  "__EQUIPE__" = $Equipe; "__CLIENT_ID__" = $clientId; "__TENANT_ID__" = (Get-TfOutput "tenant_id")
  "__STORAGE__" = $storage; "__ACR__" = (Get-TfOutput "acr_login_server"); "__TAG__" = $tag
}
$rendu = ConvertTo-Manifestes (Join-Path $PSScriptRoot "deploy") $valeurs
try {
  Invoke-Native { kubectl apply -k $rendu } "kubectl apply"
} finally { Remove-Item $rendu -Recurse -Force -ErrorAction SilentlyContinue }
Invoke-Native { kubectl -n $Equipe rollout status deploy/rh-mcp --timeout=180s } "rh-mcp"
Invoke-Native { kubectl -n $Equipe get agent,remotemcpserver } "objets kagent"

Step "6 · Le pod s'authentifie avec son identité managée"
$prouve = $false
for ($i = 1; $i -le 12 -and -not $prouve; $i++) {
  $prouve = Test-Native { kubectl -n $Equipe exec deploy/rh-mcp -- python preuve.py }
  if (-not $prouve) { Info "fédération ou rôles pas encore actifs ($i/12), nouvel essai dans 20 s"; Start-Sleep -Seconds 20 }
}
if (-not $prouve) { kubectl -n $Equipe exec deploy/rh-mcp -- python preuve.py; throw "preuve.py en échec" }
Ok "dossiers lus, modification refusée par Azure"
Info "Démo : ./demos/E-agent-rh/run.ps1 -Equipe $Equipe"
