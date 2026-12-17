<# Fonctions de la démo E, après ..\lib.ps1. #>
$script:TfRh = Join-Path $PSScriptRoot "terraform"

# terraform init, et les sorties non sensibles de la plateforme en TF_VAR_plateforme.
function Initialize-TfRh([string]$Equipe) {
  $backend = Join-Path $script:TfDir "backend.hcl"
  if (-not (Test-Path $backend)) { throw "terraform/backend.hcl absent : lancer ./scripts/deploy.ps1" }
  $env:TF_VAR_plateforme = ((terraform "-chdir=$($script:TfDir)" output -json plateforme_pour_equipes) -join "")
  if ($LASTEXITCODE -ne 0 -or -not $env:TF_VAR_plateforme) { throw "sortie plateforme_pour_equipes absente : lancer ./scripts/deploy.ps1" }
  Invoke-Native { terraform "-chdir=$($script:TfRh)" init -input=false -reconfigure "-backend-config=$backend" "-backend-config=key=demos/$Equipe-rh.tfstate" } "terraform init"
}

function Get-RhOutput([string]$Name) {
  $v = terraform "-chdir=$($script:TfRh)" output -raw $Name
  if ($LASTEXITCODE -ne 0) { throw "terraform output $Name : lancer ./demos/E-agent-rh/prepare.ps1" }
  return $v
}

# Empreinte du code du serveur : 12 caractères, stable quel que soit l'ordre des fichiers.
function Get-TagMcp([string]$Dossier) {
  $lignes = Get-ChildItem $Dossier -File | Sort-Object Name | ForEach-Object { "$($_.Name) $((Get-FileHash $_.FullName -Algorithm SHA256).Hash)" }
  $sha = [System.Security.Cryptography.SHA256]::Create()
  try { $h = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes(($lignes -join "`n"))) } finally { $sha.Dispose() }
  return (([BitConverter]::ToString($h)) -replace "-", "").ToLowerInvariant().Substring(0, 12)
}

# Copie rendue de deploy/ dans un dossier temporaire (marqueurs __X__ remplacés).
function ConvertTo-Manifestes([string]$Source, [hashtable]$Valeurs) {
  $dest = Join-Path ([IO.Path]::GetTempPath()) ("agent-rh-" + [Guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory $dest | Out-Null
  foreach ($f in Get-ChildItem $Source -Filter *.yaml) {
    $t = [IO.File]::ReadAllText($f.FullName)
    foreach ($k in $Valeurs.Keys) { $t = $t.Replace($k, [string]$Valeurs[$k]) }
    if ($t -match "__[A-Z][A-Z_]+__") { throw "marqueur non remplacé dans $($f.Name) : $($Matches[0])" }
    [IO.File]::WriteAllText((Join-Path $dest $f.Name), $t, [Text.UTF8Encoding]::new($false))
  }
  return $dest
}
