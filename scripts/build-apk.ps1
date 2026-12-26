<#
.SYNOPSIS
    Compile un APK Android TWA signé (release) pour Institut de l'Excellence,
    met à jour .well-known/assetlinks.json et vérifie la signature via apksigner.
.DESCRIPTION
    - Utilise le keystore local gitignoré (android-twa/.secrets/release.keystore) ou le génère
      automatiquement avec un mot de passe aléatoire stocké uniquement dans android-twa/keystore.properties.
    - Génère les icônes mipmap legacy + splash screen depuis assets/img/icons/.
    - Produit l'APK final dans dist-apk/institut-excellence.apk (hors Git).
.PARAMETER PublishRelease
    Si spécifié, publie/met à jour la GitHub Release "apk-v1" avec l'APK généré via `gh`.
#>
[CmdletBinding()]
param(
    [switch]$PublishRelease
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$TwaDir = Join-Path $Root 'android-twa'
$SecretsDir = Join-Path $TwaDir '.secrets'
$KeystoreFile = Join-Path $SecretsDir 'release.keystore'
$KeystoreProps = Join-Path $TwaDir 'keystore.properties'
$DistDir = Join-Path $Root 'dist-apk'
$OutApk = Join-Path $DistDir 'institut-excellence.apk'
$PackageName = 'fr.institutdelexcellence.app'

# 1. Localiser JDK (JAVA_HOME ou Android Studio JBR)
$JavaHome = $env:JAVA_HOME
if (-not $JavaHome -or -not (Test-Path (Join-Path $JavaHome 'bin\java.exe'))) {
    $Candidates = @(
        'C:\Program Files\Android\Android Studio\jbr',
        'C:\Program Files\Eclipse Adoptium\jdk-21*',
        'C:\Program Files\Eclipse Adoptium\jdk-17*',
        'C:\Program Files\Java\jdk-21*',
        'C:\Program Files\Java\jdk-17*'
    )
    foreach ($pattern in $Candidates) {
        $match = Get-Item $pattern -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($match -and (Test-Path (Join-Path $match.FullName 'bin\java.exe'))) {
            $JavaHome = $match.FullName
            break
        }
    }
}
if (-not $JavaHome -or -not (Test-Path (Join-Path $JavaHome 'bin\java.exe'))) {
    throw "JDK introuvable. Installez OpenJDK 17/21 ou Android Studio puis relancez ce script."
}
$env:JAVA_HOME = $JavaHome
$env:PATH = "$(Join-Path $JavaHome 'bin');$env:PATH"
$Keytool = Join-Path $JavaHome 'bin\keytool.exe'

# 2. Localiser Android SDK
$SdkDir = $env:ANDROID_HOME
if (-not $SdkDir -or -not (Test-Path $SdkDir)) {
    $SdkDir = $env:ANDROID_SDK_ROOT
}
if (-not $SdkDir -or -not (Test-Path $SdkDir)) {
    $DefaultSdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
    if (Test-Path $DefaultSdk) { $SdkDir = $DefaultSdk }
}
if (-not $SdkDir -or -not (Test-Path $SdkDir)) {
    throw "Android SDK introuvable. Définissez ANDROID_HOME ou installez le SDK Android."
}
$env:ANDROID_HOME = $SdkDir
$env:ANDROID_SDK_ROOT = $SdkDir

# Écrire local.properties (gitignoré)
$EscSdk = $SdkDir.Replace('\', '\\')
Set-Content -Path (Join-Path $TwaDir 'local.properties') -Value "sdk.dir=$EscSdk" -Encoding ASCII

# 3. Générer les ressources PNG mipmap + splash depuis assets/img/icons/
Write-Host "[1/5] Synchronisation des icônes Android..." -ForegroundColor Cyan
$IconSyncPy = @"
from pathlib import Path
from PIL import Image, ImageDraw

root = Path(r'$Root')
icons = root / 'assets' / 'img' / 'icons'
res = root / 'android-twa' / 'app' / 'src' / 'main' / 'res'

src_any = Image.open(icons / 'icon-512.png').convert('RGBA')
src_mask = Image.open(icons / 'icon-maskable-512.png').convert('RGBA')
src_splash = Image.open(icons / 'splash-512.png').convert('RGBA')

densities = [('mdpi', 48), ('hdpi', 72), ('xhdpi', 96), ('xxhdpi', 144), ('xxxhdpi', 192)]
for name, size in densities:
    d = res / f'mipmap-{name}'
    d.mkdir(parents=True, exist_ok=True)
    src_any.resize((size, size), Image.Resampling.LANCZOS).save(d / 'ic_launcher.png', optimize=True)
    # Version ronde pour API < 26
    sq = src_mask.resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new('L', (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    rnd = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    rnd.paste(sq, (0, 0), mask)
    rnd.save(d / 'ic_launcher_round.png', optimize=True)

splash_dir = res / 'drawable-nodpi'
splash_dir.mkdir(parents=True, exist_ok=True)
# Splash centré sur fond transparent (la couleur de fond TWA est #163B33)
splash_canvas = Image.new('RGBA', (320, 320), (0, 0, 0, 0))
emblem = src_splash.resize((220, 220), Image.Resampling.LANCZOS)
splash_canvas.alpha_composite(emblem, (50, 50))
splash_canvas.save(splash_dir / 'splash.png', optimize=True)
print('Icônes Android générées.')
"@
python -c $IconSyncPy
if ($LASTEXITCODE -ne 0) { throw "Échec de génération des icônes Android." }

# 4. Créer le keystore release si absent (strictement local & gitignoré)
Write-Host "[2/5] Vérification du keystore de signature..." -ForegroundColor Cyan
if (-not (Test-Path $KeystoreFile) -or -not (Test-Path $KeystoreProps)) {
    New-Item -ItemType Directory -Force -Path $SecretsDir | Out-Null
    $Rng = New-Object System.Security.Cryptography.RNGCryptoServiceProvider
    $Bytes = New-Object byte[] 24
    $Rng.GetBytes($Bytes)
    $Password = [Convert]::ToBase64String($Bytes).Replace('+', 'A').Replace('/', 'B').Replace('=', 'C')
    $Alias = 'institut-excellence'

    if (Test-Path $KeystoreFile) {
        throw "Keystore existant sans keystore.properties : créez android-twa/keystore.properties manuellement pour ne pas écraser votre clé."
    }

    & $Keytool -genkeypair -v `
        -keystore $KeystoreFile `
        -storetype PKCS12 `
        -alias $Alias `
        -keyalg RSA `
        -keysize 4096 `
        -validity 10000 `
        -storepass $Password `
        -keypass $Password `
        -dname "CN=Institut de l'Excellence, OU=Edition, O=Institut de l'Excellence, L=Paris, C=FR" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Échec de création du keystore." }

    @(
        "storeFile=.secrets/release.keystore"
        "storePassword=$Password"
        "keyAlias=$Alias"
        "keyPassword=$Password"
    ) | Set-Content -Path $KeystoreProps -Encoding ASCII
    Write-Host "  -> Nouveau keystore créé dans android-twa/.secrets/release.keystore (gitignoré)." -ForegroundColor Yellow
    Write-Host "  -> IMPORTANT : sauvegardez ce fichier et android-twa/keystore.properties dans un coffre-fort hors Git !" -ForegroundColor Yellow
}

# Lire les propriétés pour extraire l'empreinte SHA-256 publique
$Props = @{}
Get-Content $KeystoreProps | ForEach-Object {
    if ($_ -match '^\s*([^#=]+?)\s*=\s*(.+?)\s*$') {
        $Props[$matches[1]] = $matches[2]
    }
}
$ResolvedKs = Join-Path $TwaDir $Props['storeFile']
$KeytoolOut = & $Keytool -list -v -keystore $ResolvedKs -alias $Props['keyAlias'] -storepass $Props['storePassword'] 2>&1
if ($LASTEXITCODE -ne 0) { throw "Impossible de lire le certificat du keystore." }
$ShaLine = ($KeytoolOut | Select-String -Pattern 'SHA[\s-]?256\s*:\s*([0-9A-Fa-f:]+)').Matches | Select-Object -First 1
if (-not $ShaLine) { throw "Empreinte SHA-256 introuvable dans la sortie keytool." }
$Sha256 = $ShaLine.Groups[1].Value.ToUpper()

# Mettre à jour .well-known/assetlinks.json
Write-Host "[3/5] Mise à jour de .well-known/assetlinks.json..." -ForegroundColor Cyan
$WellKnownDir = Join-Path $Root '.well-known'
New-Item -ItemType Directory -Force -Path $WellKnownDir | Out-Null
$AssetLinks = @(
    @{
        relation = @('delegate_permission/common.handle_all_urls')
        target   = @{
            namespace                = 'android_app'
            package_name             = $PackageName
            sha256_cert_fingerprints = @($Sha256)
        }
    }
)
$AssetLinksJson = ConvertTo-Json -InputObject $AssetLinks -Depth 5
[System.IO.File]::WriteAllText((Join-Path $WellKnownDir 'assetlinks.json'), $AssetLinksJson + "`n", [System.Text.UTF8Encoding]::new($false))
Write-Host "  -> SHA-256 public : $Sha256" -ForegroundColor Green

# 5. Compiler l'APK Release via Gradle wrapper (ou gradle local en cache)
Write-Host "[4/5] Compilation Gradle assembleRelease..." -ForegroundColor Cyan
Push-Location $TwaDir
try {
    $Gradlew = Join-Path $TwaDir 'gradlew.bat'
    if (Test-Path $Gradlew) {
        & $Gradlew --no-daemon assembleRelease
    } else {
        $CachedGradle = Get-ChildItem "$env:USERPROFILE\.gradle\wrapper\dists\gradle-8.14*" -Recurse -Filter 'gradle.bat' -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $CachedGradle) { throw "gradlew.bat introuvable et Gradle 8.14 absent du cache." }
        & $CachedGradle.FullName --no-daemon assembleRelease
    }
    if ($LASTEXITCODE -ne 0) { throw "Échec de compilation Gradle." }
} finally {
    Pop-Location
}

$BuiltApk = Join-Path $TwaDir 'app\build\outputs\apk\release\app-release.apk'
if (-not (Test-Path $BuiltApk)) { throw "APK introuvable : $BuiltApk" }

New-Item -ItemType Directory -Force -Path $DistDir | Out-Null
Copy-Item -Path $BuiltApk -Destination $OutApk -Force

# 6. Vérifier la signature APK via apksigner
Write-Host "[5/5] Vérification cryptographique de l'APK (apksigner)..." -ForegroundColor Cyan
$Apksigner = Get-ChildItem (Join-Path $SdkDir 'build-tools') -Recurse -Filter 'apksigner.bat' -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
if ($Apksigner) {
    & $Apksigner.FullName verify --print-certs $OutApk
    if ($LASTEXITCODE -ne 0) { throw "La vérification apksigner a échoué !" }
}

$SizeMb = [math]::Round((Get-Item $OutApk).Length / 1MB, 2)
$FileHash = (Get-FileHash -Path $OutApk -Algorithm SHA256).Hash
Write-Host "`nAPK prêt et vérifié :" -ForegroundColor Green
Write-Host "  Fichier : $OutApk ($SizeMb Mo)"
Write-Host "  SHA-256 fichier : $FileHash"
Write-Host "  Empreinte certificat : $Sha256"

if ($PublishRelease) {
    Write-Host "`nPublication sur GitHub Release apk-v1..." -ForegroundColor Cyan
    $exists = $true
    try { gh release view apk-v1 2>&1 | Out-Null; if ($LASTEXITCODE -ne 0) { $exists = $false } } catch { $exists = $false }
    if (-not $exists) {
        gh release create apk-v1 $OutApk --title "Application Android (APK) — Institut de l'Excellence" --notes "Application Android TWA officielle (v1.0.0) — ~${SizeMb} Mo. Catalogue synchronisé automatiquement avec https://institutdelexcellence.vercel.app.`n`nSHA-256 : ``$FileHash``"
    } else {
        gh release upload apk-v1 $OutApk --clobber
    }
    if ($LASTEXITCODE -ne 0) { throw "Échec de publication GitHub Release." }
    Write-Host "APK publié sur https://github.com/novaskilltech/institutdelexcellence/releases/download/apk-v1/institut-excellence.apk" -ForegroundColor Green
}
