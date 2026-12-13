# Téléverse les livres audio MP3 générés (audio-out/*.mp3) sur GitHub Releases (tag audio-v1).
# Prérequis : GitHub CLI (gh) authentifié (`gh auth login` ou `gh auth refresh -h github.com`).
param(
    [string]$Repo = "novaskilltech/institutdelexcellence",
    [string]$Tag = "audio-v1",
    [string]$File = ""
)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$outDir = Join-Path $root "audio-out"

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "GitHub CLI (gh) est introuvable. Installez-le depuis https://cli.github.com/"
}

gh auth status | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Session GitHub CLI expirée. Exécutez d'abord : gh auth refresh -h github.com"
}

$files = if ($File) {
    @(Get-Item $File)
} else {
    Get-ChildItem -Path $outDir -Filter "*.mp3" -ErrorAction SilentlyContinue
}
if (-not $files -or $files.Count -eq 0) {
    throw "Aucun fichier MP3 trouvé dans $outDir."
}

$null = gh release view $Tag --repo $Repo 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "Création de la release GitHub $Tag..." -ForegroundColor Cyan
    gh release create $Tag --repo $Repo `
        --title "Livres audio — Institut de l'Excellence" `
        --notes "Versions audio MP3 (FR & AR) des ouvrages en accès libre de l'Institut de l'Excellence."
    if ($LASTEXITCODE -ne 0) { throw "Impossible de créer la release $Tag." }
}

foreach ($f in $files) {
    Write-Host "Upload $($f.Name) ($([math]::Round($f.Length / 1MB, 2)) Mo)..." -ForegroundColor Cyan
    gh release upload $Tag $f.FullName --repo $Repo --clobber
    if ($LASTEXITCODE -ne 0) { throw "Échec de l'upload pour $($f.Name)." }
    Write-Host "  -> https://github.com/$Repo/releases/download/$Tag/$($f.Name)" -ForegroundColor Green
}
Write-Host "Tous les fichiers audio sont publiés sur la release $Tag." -ForegroundColor Green
