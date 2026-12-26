#!/usr/bin/env python3
"""Ajoute ou met à jour une vidéo 9/16 dans videos.json (hybride gratuit : GitHub Releases video-v1 + YouTube).

Exemples :
  # 1. Ajouter un MP4 local, l'optimiser, extraire sa miniature 9/16 et le téléverser sur GitHub Releases
  python scripts/ajouter-video.py --mp4 video.mp4 --titre "Titre" --theme coran --langue ar --livre qalun-livre-complet-a5 --optimize --upload

  # 2. Ajouter une vidéo ou un Short YouTube (sans hébergement ni cookie avant clic)
  python scripts/ajouter-video.py --youtube "https://www.youtube.com/shorts/XXXXXXXXXXX" --titre "Titre" --theme education --langue fr

  # 3. Scanner un dossier d'import (nouvelles-videos/a-publier/*.mp4 + .json optionnel)
  python scripts/ajouter-video.py --scan --optimize --upload
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEOS_JSON = ROOT / "videos.json"
LIVRES_JSON = ROOT / "livres.json"
POSTERS_DIR = ROOT / "assets" / "img" / "videos"
CACHE_DIR = ROOT / ".video-cache"
INBOX_DIR = ROOT / "nouvelles-videos" / "a-publier"

DEFAULT_REPO = "novaskilltech/institutdelexcellence"
DEFAULT_RELEASE_TAG = "video-v1"
DEFAULT_SITE_URL = "https://institutdelexcellence.vercel.app"
VALID_THEMES = ("histoires", "priere", "education", "coran", "fiqh", "payants")
LANG_MAP = {
    "fr": "Français",
    "français": "Français",
    "francais": "Français",
    "ar": "العربية",
    "arabe": "العربية",
    "arabic": "العربية",
    "العربية": "العربية",
    "en": "English",
    "english": "English",
    "anglais": "English",
}


def slugify(text: str) -> str:
    norm = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-zA-Z0-9]+", "-", norm.lower()).strip("-")
    return s or "video"


def format_duration(seconds: int) -> str:
    s = max(0, int(seconds))
    h_part, rem = divmod(s, 3600)
    m_part, s_part = divmod(rem, 60)
    return f"{h_part}:{m_part:02d}:{s_part:02d}" if h_part else f"{m_part:02d}:{s_part:02d}"


def extract_yt_id(url: str) -> str:
    m = re.search(r"(?:youtube\.com/(?:shorts/|watch\?v=|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})", url.strip())
    return m.group(1) if m else ""


def find_ffmpeg() -> str:
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as exc:
        raise SystemExit("ffmpeg introuvable. Installez ffmpeg ou imageio-ffmpeg (pip install imageio-ffmpeg).") from exc


def probe_mp4(mp4_path: Path) -> tuple[int, int, int]:
    """Retourne (duree_sec, width, height) via OpenCV si disponible."""
    try:
        import cv2
    except ImportError:
        return 0, 0, 0
    cap = cv2.VideoCapture(str(mp4_path))
    if not cap.isOpened():
        return 0, 0, 0
    fps = cap.get(cv2.CAP_PROP_FPS) or 0
    frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    cap.release()
    dur = int(round(frames / fps)) if fps > 0 and frames > 0 else 0
    return dur, w, h


def optimize_mp4(src: Path, dest: Path) -> Path:
    """Ré-encode en MP4 H.264/AAC compatible mobile et web avec moov atom en tête (faststart)."""
    ffmpeg = find_ffmpeg()
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg, "-y", "-i", str(src),
        "-c:v", "libx264", "-preset", "medium", "-crf", "24", "-pix_fmt", "yuv420p",
        "-vf", "scale='min(1080,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        str(dest),
    ]
    print(f"[ffmpeg] Optimisation : {src.name} -> {dest.name}")
    subprocess.run(cmd, check=True)
    return dest


def extract_poster_webp(mp4_path: Path, slug: str) -> str:
    """Extrait une frame à ~15 % de la vidéo et l'enregistre en WebP 9/16."""
    try:
        import cv2
        from PIL import Image
    except ImportError:
        print("[poster] cv2 ou Pillow absent : extraction automatique ignorée.")
        return ""
    cap = cv2.VideoCapture(str(mp4_path))
    if not cap.isOpened():
        return ""
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    target = max(0, int(total * 0.15))
    cap.set(cv2.CAP_PROP_POS_FRAMES, target)
    ok, frame = cap.read()
    if not ok:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        ok, frame = cap.read()
    cap.release()
    if not ok:
        return ""
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    im = Image.fromarray(rgb)
    # Recadrage léger si très large, sans déformer
    POSTERS_DIR.mkdir(parents=True, exist_ok=True)
    out = POSTERS_DIR / f"{slug}.webp"
    im.thumbnail((720, 1280), Image.Resampling.LANCZOS)
    im.save(out, format="WEBP", quality=86, method=6)
    rel = f"assets/img/videos/{slug}.webp"
    print(f"[poster] Miniature créée : {rel}")
    return rel


def upload_to_github_release(mp4_path: Path, repo: str, tag: str) -> str:
    """Crée la release GitHub si absente et téléverse le MP4 (gratuit, hors Git)."""
    check = subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if check.returncode != 0:
        print(f"[release] Création de la release {tag} sur {repo}...")
        subprocess.run(
            [
                "gh", "release", "create", tag,
                "--repo", repo,
                "--title", "Vidéos 9/16 — Institut de l'Excellence",
                "--notes", "Stockage gratuit hors Git des vidéos verticales 9/16 de la vidéothèque.",
            ],
            check=True,
        )
    print(f"[release] Téléversement de {mp4_path.name} vers {tag}...")
    subprocess.run(
        ["gh", "release", "upload", tag, str(mp4_path), "--repo", repo, "--clobber"],
        check=True,
    )
    return f"https://github.com/{repo}/releases/download/{tag}/{mp4_path.name}"


def load_json_list(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def save_videos(entries: list[dict]) -> None:
    VIDEOS_JSON.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def upsert_video(entries: list[dict], item: dict) -> list[dict]:
    for idx, existing in enumerate(entries):
        if existing.get("slug") == item["slug"]:
            entries[idx] = item
            return entries
    entries.insert(0, item)
    return entries


def process_one(
    *,
    titre: str,
    theme: str,
    langue_raw: str,
    slug: str = "",
    accroche: str = "",
    description: str = "",
    livre: str = "",
    poster: str = "",
    use_book_cover: bool = False,
    duree_str: str = "",
    date_str: str = "",
    featured: bool = False,
    mp4_path: Path | None = None,
    youtube_url: str = "",
    optimize: bool = False,
    upload: bool = False,
    repo: str = DEFAULT_REPO,
    release_tag: str = DEFAULT_RELEASE_TAG,
) -> dict:
    if theme not in VALID_THEMES:
        raise SystemExit(f"Thème invalide '{theme}'. Choix : {', '.join(VALID_THEMES)}")
    langue = LANG_MAP.get(langue_raw.strip().lower(), langue_raw.strip() or "Français")
    final_slug = slugify(slug or titre or (mp4_path.stem if mp4_path else "video"))
    books = {b["slug"]: b for b in load_json_list(LIVRES_JSON)}
    if livre and livre not in books:
        print(f"[warn] livre_slug '{livre}' introuvable dans livres.json.")

    duree_sec = 0
    video_url = ""
    yt_clean = ""

    if youtube_url:
        yt_id = extract_yt_id(youtube_url)
        if not yt_id:
            raise SystemExit(f"URL YouTube invalide : {youtube_url}")
        yt_clean = youtube_url.strip()
    elif mp4_path:
        if not mp4_path.is_file():
            raise SystemExit(f"Fichier MP4 introuvable : {mp4_path}")
        working = mp4_path
        if optimize:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            working = optimize_mp4(mp4_path, CACHE_DIR / f"{final_slug}.mp4")
        elif working.name != f"{final_slug}.mp4":
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            copied = CACHE_DIR / f"{final_slug}.mp4"
            shutil.copy2(working, copied)
            working = copied
        duree_sec, w, h = probe_mp4(working)
        if w and h and w > h:
            print(f"[info] Attention : la vidéo est en paysage ({w}x{h}), la vidéothèque est optimisée pour le 9/16 vertical.")
        if upload:
            video_url = upload_to_github_release(working, repo, release_tag)
        else:
            video_url = f"https://github.com/{repo}/releases/download/{release_tag}/{final_slug}.mp4"
            print(f"[info] --upload non activé : URL prévue = {video_url}")
        if not poster and not (use_book_cover and livre in books):
            poster = extract_poster_webp(working, final_slug)
    else:
        raise SystemExit("Fournissez soit --mp4, soit --youtube, soit --scan.")

    if use_book_cover and livre in books:
        poster = f"assets/img/couvertures/{livre}.webp"

    if duree_str:
        m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{2})", duree_str.strip())
        if m:
            duree_sec = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    elif duree_sec:
        duree_str = format_duration(duree_sec)

    if not date_str:
        import datetime
        date_str = datetime.date.today().strftime("%Y-%m")

    return {
        "slug": final_slug,
        "titre": titre.strip(),
        "accroche": accroche.strip(),
        "description": description.strip(),
        "categorie_id": theme,
        "langue": langue,
        "duree": duree_str.strip(),
        "duree_sec": duree_sec,
        "date": date_str,
        "video_url": video_url,
        "youtube_url": yt_clean,
        "poster": poster.strip(),
        "livre_slug": livre.strip(),
        "mise_en_avant": bool(featured),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Ajoute une vidéo 9/16 dans videos.json (GitHub Releases + YouTube).")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--mp4", help="Chemin vers un fichier vidéo MP4 local.")
    src.add_argument("--youtube", help="URL YouTube / Shorts.")
    src.add_argument("--scan", action="store_true", help=f"Scanner {INBOX_DIR.relative_to(ROOT)} (*.mp4 + .json).")

    p.add_argument("--titre", default="", help="Titre affiché sur la carte et le lecteur.")
    p.add_argument("--accroche", default="", help="Sous-titre court.")
    p.add_argument("--description", default="", help="Description affichée dans le lecteur.")
    p.add_argument("--theme", choices=VALID_THEMES, default="education", help="Thématique (identique aux livres).")
    p.add_argument("--langue", default="fr", help="Langue : fr, ar ou en.")
    p.add_argument("--slug", default="", help="Identifiant URL (généré automatiquement si omis).")
    p.add_argument("--livre", default="", help="Slug d'un livre de livres.json pour lier la vidéo au livre.")
    p.add_argument("--poster", default="", help="Chemin relatif ou URL https:// d'une miniature 9/16.")
    p.add_argument("--use-book-cover", action="store_true", help="Utiliser la couverture du livre lié comme poster.")
    p.add_argument("--duree", default="", help="Durée format MM:SS (auto-détectée sur MP4).")
    p.add_argument("--date", default="", help="Mois de publication YYYY-MM.")
    p.add_argument("--featured", action="store_true", help="Mettre la vidéo en avant dans le Hero.")
    p.add_argument("--optimize", action="store_true", help="Ré-encoder le MP4 en H.264/AAC faststart mobile.")
    p.add_argument("--upload", action="store_true", help="Téléverser le MP4 sur GitHub Releases (video-v1).")
    p.add_argument("--repo", default=DEFAULT_REPO, help="Dépôt GitHub cible.")
    p.add_argument("--release-tag", default=DEFAULT_RELEASE_TAG, help="Tag GitHub Release (défaut: video-v1).")
    p.add_argument("--site-url", default=DEFAULT_SITE_URL, help="URL publique pour build.py.")
    p.add_argument("--no-build", action="store_true", help="Ne pas relancer build.py automatiquement.")
    args = p.parse_args()

    entries = load_json_list(VIDEOS_JSON)
    added = 0

    if args.scan:
        if not INBOX_DIR.is_dir():
            INBOX_DIR.mkdir(parents=True, exist_ok=True)
            print(f"[scan] Dossier créé : {INBOX_DIR}. Déposez-y des .mp4 (+ .json sidecar optionnel).")
            return
        files = sorted(INBOX_DIR.glob("*.mp4"))
        if not files:
            print(f"[scan] Aucun .mp4 trouvé dans {INBOX_DIR}.")
            return
        for mp4 in files:
            meta_file = mp4.with_suffix(".json")
            meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.is_file() else {}
            item = process_one(
                titre=meta.get("titre") or mp4.stem.replace("_", " ").replace("-", " "),
                theme=meta.get("categorie_id") or meta.get("theme") or args.theme,
                langue_raw=meta.get("langue") or args.langue,
                slug=meta.get("slug") or mp4.stem,
                accroche=meta.get("accroche", ""),
                description=meta.get("description", ""),
                livre=meta.get("livre_slug") or meta.get("livre", ""),
                poster=meta.get("poster", ""),
                use_book_cover=bool(meta.get("use_book_cover", False)),
                duree_str=meta.get("duree", ""),
                date_str=meta.get("date", ""),
                featured=bool(meta.get("mise_en_avant", False)),
                mp4_path=mp4,
                optimize=args.optimize,
                upload=args.upload,
                repo=args.repo,
                release_tag=args.release_tag,
            )
            entries = upsert_video(entries, item)
            added += 1
            print(f"[ok] Ajouté : {item['slug']} ({item['titre']})")
    else:
        if not args.titre.strip():
            raise SystemExit("--titre est requis avec --mp4 ou --youtube.")
        item = process_one(
            titre=args.titre,
            theme=args.theme,
            langue_raw=args.langue,
            slug=args.slug,
            accroche=args.accroche,
            description=args.description,
            livre=args.livre,
            poster=args.poster,
            use_book_cover=args.use_book_cover,
            duree_str=args.duree,
            date_str=args.date,
            featured=args.featured,
            mp4_path=Path(args.mp4) if args.mp4 else None,
            youtube_url=args.youtube or "",
            optimize=args.optimize,
            upload=args.upload,
            repo=args.repo,
            release_tag=args.release_tag,
        )
        entries = upsert_video(entries, item)
        added = 1
        print(f"[ok] Ajouté : {item['slug']} ({item['titre']})")

    save_videos(entries)
    print(f"[videos.json] {added} entrée(s) enregistrée(s) ({len(entries)} au total).")

    if not args.no_build:
        cmd = [sys.executable, str(ROOT / "build.py")]
        if args.site_url:
            cmd += ["--site-url", args.site_url]
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
