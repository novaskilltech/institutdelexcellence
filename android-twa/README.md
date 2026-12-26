# Application Android TWA — Institut de l’Excellence

Ce dossier contient le projet Android **Trusted Web Activity (TWA)** officiel de la bibliothèque [Institut de l’Excellence](https://institutdelexcellence.vercel.app/).

## Caractéristiques techniques

- **Identifiant (`applicationId`)** : `fr.institutdelexcellence.app`
- **Architecture** : Trusted Web Activity (`com.google.androidbrowserhelper:androidbrowserhelper:2.6.2`)
- **Poids de l’APK** : ~0,7 Mo (< 1 Mo — les PDF et livres audio restent chargés à la demande depuis le site/Releases)
- **Mises à jour** : automatiques dès qu’un nouveau livre, audio ou vidéo est publié sur le site (aucune recompilation d’APK nécessaire)
- **Compatibilité** : Android 5.0+ (`minSdk 21`, `targetSdk 35`, `compileSdk 36`), support RTL (العربية)

## Compilation locale (Windows PowerShell)

Depuis la racine du dépôt :

```powershell
./scripts/build-apk.ps1
```

Ce script :
1. synchronise les icônes Android depuis `assets/img/icons/` ;
2. génère (si absent) le keystore local dans `android-twa/.secrets/release.keystore` (gitignoré) ;
3. met à jour `/.well-known/assetlinks.json` avec l’empreinte publique SHA-256 du certificat ;
4. compile et signe l’APK release (`dist-apk/institut-excellence.apk`) puis le vérifie via `apksigner`.

Pour publier l’APK directement dans la GitHub Release `apk-v1` :

```powershell
./scripts/build-apk.ps1 -PublishRelease
```

## Sécurité du Keystore (CRITIQUE)

- `android-twa/.secrets/release.keystore` et `android-twa/keystore.properties` sont **strictement exclus de Git** (`.gitignore`).
- **Sauvegardez ces deux fichiers hors du dépôt** (coffre-fort / gestionnaire de mots de passe) : perdre le keystore empêcherait de signer les futures mises à jour de l’APK.
- Pour activer le workflow GitHub Actions [`.github/workflows/build-apk.yml`](../.github/workflows/build-apk.yml), ajoutez ces 4 secrets dans **Settings → Secrets and variables → Actions** :
  - `ANDROID_KEYSTORE_BASE64` (`[Convert]::ToBase64String([IO.File]::ReadAllBytes("android-twa/.secrets/release.keystore"))`)
  - `ANDROID_KEYSTORE_PASSWORD`
  - `ANDROID_KEY_ALIAS`
  - `ANDROID_KEY_PASSWORD`

## Vérification en production (après déploiement Vercel)

Pour que l’APK s’ouvre **plein écran sans barre d’adresse Chrome**, vérifier que ces URL répondent en **HTTP 200 OK** :
- `https://institutdelexcellence.vercel.app/.well-known/assetlinks.json` (`Content-Type: application/json`)
- `https://institutdelexcellence.vercel.app/manifest.webmanifest`
- `https://institutdelexcellence.vercel.app/sw.js`
