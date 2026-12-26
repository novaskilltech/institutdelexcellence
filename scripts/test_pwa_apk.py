#!/usr/bin/env python3
"""Tests de validation PWA + Android TWA (DoD) pour Institut de l'Excellence."""
from __future__ import annotations
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ERRORS: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        ERRORS.append(msg)
        print(f"[KO] {msg}")
    else:
        print(f"[OK] {msg}")


# 1. Manifest PWA
manifest_path = ROOT / "manifest.webmanifest"
check(manifest_path.is_file(), "manifest.webmanifest existe")
if manifest_path.is_file():
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    for key in ("id", "name", "short_name", "start_url", "scope", "display", "theme_color", "background_color", "icons"):
        check(bool(m.get(key)), f"manifest.{key} défini")
    check(m.get("display") == "standalone", "manifest.display == standalone")
    icons = m.get("icons", [])
    check(any(i.get("sizes") == "192x192" and i.get("purpose") == "any" for i in icons), "Icône PNG 192x192 (any) présente")
    check(any(i.get("sizes") == "512x512" and i.get("purpose") == "any" for i in icons), "Icône PNG 512x512 (any) présente")
    check(any(i.get("sizes") == "192x192" and i.get("purpose") == "maskable" for i in icons), "Icône PNG 192x192 (maskable) présente")
    check(any(i.get("sizes") == "512x512" and i.get("purpose") == "maskable" for i in icons), "Icône PNG 512x512 (maskable) présente")
    for icon in icons:
        src = icon.get("src", "").lstrip("/")
        check((ROOT / src).is_file(), f"Fichier icône existe : {src}")

# 2. Service Worker & syntaxe JS
sw_path = ROOT / "sw.js"
check(sw_path.is_file(), "sw.js existe à la racine")
if sw_path.is_file():
    sw_txt = sw_path.read_text(encoding="utf-8")
    for token in ("/offline.html", "/pdfs/", ".mp4", ".mp3", ".apk", "/.well-known/", "range"):
        check(token in sw_txt, f"sw.js gère/exclut correctement {token}")
    res = subprocess.run(["node", "--check", str(sw_path)], capture_output=True, text=True)
    check(res.returncode == 0, "Syntaxe JS valide pour sw.js")

main_js = ROOT / "assets/js/main.js"
res_main = subprocess.run(["node", "--check", str(main_js)], capture_output=True, text=True)
check(res_main.returncode == 0, "Syntaxe JS valide pour assets/js/main.js")

# 3. Configuration Vercel
vercel_path = ROOT / "vercel.json"
check(vercel_path.is_file(), "vercel.json existe")
if vercel_path.is_file():
    vj = json.loads(vercel_path.read_text(encoding="utf-8"))
    sources = [h.get("source") for h in vj.get("headers", [])]
    for s in ("/.well-known/assetlinks.json", "/manifest.webmanifest", "/sw.js"):
        check(s in sources, f"vercel.json configure les headers de {s}")

# 4. Pages HTML (PWA + OpenGraph + Twitter Card + section #application)
og_required = (
    'property="og:title"',
    'property="og:description"',
    'property="og:image"',
    'property="og:url"',
    'property="og:type"',
    'property="og:site_name"',
    'property="og:locale"',
    'name="twitter:card" content="summary_large_image"',
    'name="twitter:title"',
    'name="twitter:description"',
    'name="twitter:image"',
    'rel="manifest"',
    'rel="apple-touch-icon"',
)
for rel in ("index.html", "en/index.html", "ar/index.html", "offline.html"):
    p = ROOT / rel
    check(p.is_file(), f"Page générée existe : {rel}")
    if p.is_file():
        html_txt = p.read_text(encoding="utf-8")
        missing = [tag for tag in og_required if tag not in html_txt]
        check(not missing, f"{rel} contient toutes les balises OG/Twitter/PWA" + (f" (manque: {missing})" if missing else ""))
        if rel != "offline.html":
            check('id="application"' in html_txt and "data-pwa-install" in html_txt and "data-apk-download" in html_txt,
                  f"{rel} expose la section #application (PWA + APK)")

# 5. Digital Asset Links
al_path = ROOT / ".well-known/assetlinks.json"
check(al_path.is_file(), ".well-known/assetlinks.json existe")
if al_path.is_file():
    al = json.loads(al_path.read_text(encoding="utf-8"))
    check(isinstance(al, list) and len(al) >= 1, "assetlinks.json est un tableau JSON non vide")
    if isinstance(al, list) and al:
        tgt = al[0].get("target", {})
        check(tgt.get("package_name") == "fr.institutdelexcellence.app", "assetlinks package_name exact")
        fps = tgt.get("sha256_cert_fingerprints", [])
        fp_ok = bool(fps) and all(re.fullmatch(r"[0-9A-F]{2}(:[0-9A-F]{2}){31}", fp) for fp in fps)
        check(fp_ok, "assetlinks sha256_cert_fingerprints au format SHA-256 valide")

# 6. Sécurité Git : aucun secret ni keystore suivi
git_ls = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
tracked = git_ls.stdout.splitlines()
forbidden_tracked = [f for f in tracked if f.endswith((".keystore", ".jks", ".apk")) or "keystore.properties" in f or ".secrets/" in f]
check(not forbidden_tracked, f"Aucun secret/keystore/APK suivi dans Git ({forbidden_tracked})")

# 7. Validation de l'APK compilé
apk_path = ROOT / "dist-apk/institut-excellence.apk"
check(apk_path.is_file(), "APK release compilé existe : dist-apk/institut-excellence.apk")
if apk_path.is_file():
    size_mb = apk_path.stat().st_size / (1024 * 1024)
    check(0.2 < size_mb < 10.0, f"Taille APK légère et conforme ({size_mb:.2f} Mo < 10 Mo)")
    with zipfile.ZipFile(apk_path, "r") as zf:
        names = set(zf.namelist())
        check("AndroidManifest.xml" in names, "APK contient AndroidManifest.xml")
        check("classes.dex" in names, "APK contient classes.dex")
        check("resources.arsc" in names, "APK contient resources.arsc")
        check(any(n.startswith("META-INF/") and n.endswith((".RSA", ".EC", ".DSA")) for n in names), "APK contient une signature V1/V2/V3")

if ERRORS:
    print(f"\nÉCHEC : {len(ERRORS)} contrôle(s) en erreur.")
    sys.exit(1)
print("\nSUCCÈS : Tous les contrôles PWA + Android TWA + Sécurité sont verts.")
