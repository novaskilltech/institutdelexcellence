#!/usr/bin/env python3
"""Génère les versions audio (MP3) des livres de l'Institut de l'Excellence dans leur langue.

Fonctionnalités :
- Extraction texte depuis les PDF (pypdf) + nettoyage déterministe FR/AR (NFKC, césures,
  en-têtes répétitifs, numéros de page, sommaire).
- Normalisation verbatim optionnelle via gpt-4o-mini pour réparer les artefacts d'encodage PDF
  (notamment ligatures/hamzas arabes) sans jamais résumer ni omettre le texte de l'auteur.
- Synthèse vocale par adaptateur interchangeable :
  * openai (défaut) : gpt-4o-mini-tts (licence commerciale, instructions FR/AR natives)
  * gemini          : gemini-3.8-flash-tts (Interactions API)
- Cache par segment (.audio-cache/<slug>/) pour reprise automatique sans repayement.
- Assemblage MP3 64 kbps mono 24 kHz + tags ID3 via ffmpeg (imageio_ffmpeg ou PATH).
- Mise à jour optionnelle de livres.json et upload vers GitHub Releases (gh CLI).

Sécurité :
- Les clés API sont lues uniquement depuis les variables d'environnement (OPENAI_API_KEY /
  GEMINI_API_KEY) et ne sont jamais écrites dans le dépôt ni dans les logs.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.request
import wave
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "livres.json"
CACHE_ROOT = ROOT / ".audio-cache"
OUT_ROOT = ROOT / "audio-out"

DEFAULT_REPO = "novaskilltech/institutdelexcellence"
DEFAULT_RELEASE_TAG = "audio-v1"

OPENAI_TTS_MODEL = "gpt-4o-mini-tts"
OPENAI_CLEAN_MODEL = "gpt-4o-mini"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_AUDIO_MODEL = "openai/gpt-audio-mini"
OPENROUTER_CLEAN_MODEL = "mistralai/mistral-small-3.2-24b-instruct"
MISTRAL_BASE_URL = "https://api.mistral.ai/v1"
MISTRAL_TTS_MODEL = "voxtral-mini-tts-3-0"
MISTRAL_CLEAN_MODEL = "mistral-small-latest"
AZURE_DEFAULT_REGION = "francecentral"
AZURE_DEFAULT_VOICE_FR = "fr-FR-HenriNeural"
AZURE_DEFAULT_VOICE_AR = "ar-SA-HamedNeural"
GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"


def load_local_dotenv() -> None:
    """Charge .env local (ignoré par Git) sans écraser les variables déjà définies."""
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


OPENROUTER_VERBATIM_PROMPTS = {
    "fr": (
        "Tu es un moteur de synthèse vocale (TTS) professionnel pour l'Institut de l'Excellence. "
        "Tu ne réponds jamais à l'utilisateur et n'ajoutes aucun commentaire, aucune salutation ni introduction : "
        "tu prononces UNIQUEMENT et MOT POUR MOT le texte exact situé entre <TEXTE> et </TEXTE>, "
        "en français, avec une voix posée, claire, chaleureuse et respectueuse, en prononçant avec soin les termes arabes cités."
    ),
    "ar": (
        "أنت محرك تحويل نص إلى كلام (TTS) احترافي لمعهد الإحسان لتعليم القرآن. "
        "لا تجيب أبداً على المستخدم ولا تضيف أي تحية أو مقدمة أو تعليق أو تلخيص : "
        "بل تنطق فقط وبشكل حرفي كلمة بكلمة النص الدقيق المحصور بين <TEXT> و </TEXT> "
        "باللغة العربية الفصحى الواضحة بصوت راوٍ هادئ ووقور ومخارج حروف سليمة."
    ),
}

VOICE_INSTRUCTIONS = {
    "fr": (
        "Tu es le narrateur officiel des livres audio de l'Institut de l'Excellence. "
        "Lis ce texte en français avec une voix posée, claire, chaleureuse et respectueuse. "
        "Marque des pauses naturelles après les titres et entre les paragraphes. "
        "Prononce avec soin et naturel les termes arabes ou islamiques intégrés au texte français."
    ),
    "ar": (
        "أنت الراوي الرسمي للكتب الصوتية لمعهد الإحسان لتعليم القرآن. "
        "اقرأ هذا النص باللغة العربية الفصحى الواضحة بصوت هادئ ووقور ومتمكن. "
        "التزم بمخارج الحروف الصحيحة والتوقف الطبيعي عند علامات الترقيم وعناوين الفصول، "
        "وتأنَّ عند قراءة الآيات القرآنية والأحاديث النبوية."
    ),
}

ARABIC_DIGITS_RE = re.compile(r"^[\s0-9\u0660-\u0669\u06F0-\u06F9•·\-–—|/_.,:;]+$")
DECORATIVE_LINE_RE = re.compile(r"^[\s._\-–—=•·*✦◈✧~|]+$")
FOOTNOTE_TAG_RE = re.compile(r"\[[A-Za-z]{0,3}\d{1,3}\]")
ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06FF]")


def detect_book_lang(book: dict) -> str:
    """Retourne 'ar' pour les livres arabes, sinon 'fr'."""
    lang_raw = str(book.get("langue") or "").strip().lower()
    if "ar" in lang_raw or "عرب" in lang_raw:
        return "ar"
    if ARABIC_CHAR_RE.search(str(book.get("titre") or "")):
        return "ar"
    return "fr"


def is_paid_book(book: dict) -> bool:
    return (
        book.get("categorie_id") == "payants"
        or bool(book.get("payant"))
        or bool(book.get("prix"))
    )


def get_ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError as exc:
        raise RuntimeError(
            "ffmpeg introuvable. Installez ffmpeg ou `pip install imageio-ffmpeg`."
        ) from exc


def extract_pdf_pages(pdf_path: Path) -> list[str]:
    """Extrait le texte page par page en ordre logique via pypdf (fallback fitz)."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        return [(page.extract_text() or "") for page in reader.pages]
    except ImportError:
        import fitz

        with fitz.open(str(pdf_path)) as doc:
            return [page.get_text("text") for page in doc]


def _normalize_line_key(line: str) -> str:
    s = unicodedata.normalize("NFKC", line).strip()
    s = re.sub(r"[0-9\u0660-\u0669]+", "#", s)
    s = re.sub(r"\s+", " ", s)
    return s.lower()


def _is_toc_page(lines: list[str]) -> bool:
    """Détecte une page de sommaire / table des matières pour éviter de lire des colonnes de chiffres."""
    if not lines:
        return False
    joined_head = " ".join(lines[:4]).lower()
    has_toc_title = any(
        kw in joined_head
        for kw in ("sommaire", "table des matières", "فهرس", "المحتويات", "الفهرس")
    )
    if not has_toc_title:
        return False
    num_lines = sum(1 for ln in lines if ARABIC_DIGITS_RE.match(ln.strip()))
    dotted_lines = sum(1 for ln in lines if "...." in ln or "…" in ln)
    return (num_lines >= 5) or (dotted_lines >= 4) or (len(lines) >= 8 and num_lines / max(1, len(lines)) > 0.25)


def clean_extracted_pages(pages: list[str], lang: str, book: dict) -> str:
    """Nettoyage déterministe FR/AR : NFKC, en-têtes/pieds répétitifs, césures, sommaire, pagination."""
    page_lines: list[list[str]] = []
    for raw in pages:
        txt = unicodedata.normalize("NFKC", raw or "")
        txt = txt.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in txt.split("\n")]
        lines = [ln for ln in lines if ln]
        page_lines.append(lines)

    # Détecter les en-têtes/pieds de page courants répétés sur >= 30% des pages non vides.
    non_empty = [ls for ls in page_lines if ls]
    threshold = max(3, int(len(non_empty) * 0.30))
    edge_counter: Counter[str] = Counter()
    for ls in non_empty:
        edge_counter[_normalize_line_key(ls[0])] += 1
        if len(ls) > 1:
            edge_counter[_normalize_line_key(ls[-1])] += 1
    repeated_edges = {k for k, v in edge_counter.items() if v >= threshold and len(k) <= 120}

    cleaned_pages: list[str] = []
    for idx, ls in enumerate(page_lines):
        if not ls:
            continue
        # Ignorer la couverture (page 1) si très courte.
        if idx == 0 and sum(len(x) for x in ls) < 120:
            continue
        if _is_toc_page(ls):
            continue

        kept: list[str] = []
        for pos, ln in enumerate(ls):
            if pos in (0, len(ls) - 1) and _normalize_line_key(ln) in repeated_edges:
                continue
            if ARABIC_DIGITS_RE.match(ln) or DECORATIVE_LINE_RE.match(ln):
                continue
            # Supprimer les suites de points décoratifs / URLs techniques longues.
            ln = re.sub(r"\.{4,}", " ", ln)
            ln = re.sub(r"https?://\S+", "", ln)
            ln = FOOTNOTE_TAG_RE.sub("", ln)
            ln = re.sub(r"\s{2,}", " ", ln).strip()
            if ln:
                kept.append(ln)

        if not kept:
            continue

        # Recomposer les paragraphes et dé-césurer en français.
        merged_lines: list[str] = []
        for ln in kept:
            if merged_lines and lang == "fr" and re.search(r"[A-Za-zÀ-ÿ][-‐‑]$", merged_lines[-1]):
                merged_lines[-1] = merged_lines[-1][:-1] + ln
            elif (
                merged_lines
                and not re.search(r"[.!?:؟؛»\"»)\]]$", merged_lines[-1])
                and len(merged_lines[-1]) > 42
                and not ln.startswith(("—", "-", "•", "✦", "«", "1.", "2.", "3.", "4.", "5."))
            ):
                merged_lines[-1] = merged_lines[-1] + " " + ln
            else:
                merged_lines.append(ln)

        cleaned_pages.append("\n".join(merged_lines))

    # Introduction naturelle de l'ouvrage.
    titre = str(book.get("titre") or "").strip()
    auteur = str(book.get("auteur") or "").strip()
    if lang == "ar":
        intro = f"{titre}."
        if auteur:
            intro += f"\nتأليف : {auteur}."
    else:
        intro = f"{titre}."
        if auteur:
            intro += f"\nPar {auteur}."

    body = "\n\n".join(cleaned_pages)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return f"{intro}\n\n{body}\n"


def split_text_chunks(text: str, max_chars: int = 1600) -> list[str]:
    """Découpe un texte en segments propres sans couper au milieu d'une phrase."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    buf: list[str] = []
    buf_len = 0

    def flush() -> None:
        nonlocal buf, buf_len
        if buf:
            chunks.append("\n\n".join(buf))
            buf = []
            buf_len = 0

    sentence_split = re.compile(r"(?<=[.!?\u061F\u061B])\s+")

    for para in paragraphs:
        if len(para) <= max_chars:
            if buf_len + len(para) + (2 if buf else 0) <= max_chars:
                buf.append(para)
                buf_len += len(para) + (2 if len(buf) > 1 else 0)
            else:
                flush()
                buf.append(para)
                buf_len = len(para)
        else:
            flush()
            sentences = sentence_split.split(para)
            cur = ""
            for sent in sentences:
                sent = sent.strip()
                if not sent:
                    continue
                if len(sent) > max_chars:
                    # Ultime repli : découpe sur espace
                    words = sent.split(" ")
                    for w in words:
                        if len(cur) + len(w) + 1 > max_chars and cur:
                            chunks.append(cur.strip())
                            cur = w
                        else:
                            cur = f"{cur} {w}".strip()
                elif len(cur) + len(sent) + 1 > max_chars and cur:
                    chunks.append(cur.strip())
                    cur = sent
                else:
                    cur = f"{cur} {sent}".strip()
            if cur:
                chunks.append(cur.strip())

    flush()
    return chunks


def llm_repair_narration_text(
    text: str,
    lang: str,
    cache_dir: Path,
    provider: str = "openrouter",
    clean_model_override: str = "",
    workers: int = 6,
) -> str:
    """Répare les artefacts d'extraction PDF (hamzas/lettres sautées, en-têtes résiduels)
    sans jamais résumer ni omettre le texte original, avec cache disque et garde-fou de longueur.
    """
    from openai import OpenAI

    if provider == "mistral" and os.environ.get("MISTRAL_API_KEY"):
        client = OpenAI(base_url=MISTRAL_BASE_URL, api_key=os.environ["MISTRAL_API_KEY"])
        clean_model = clean_model_override or MISTRAL_CLEAN_MODEL
    elif provider == "openrouter" or (
        bool(os.environ.get("OPENROUTER_API_KEY")) and not os.environ.get("OPENAI_API_KEY")
    ):
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            return text
        client = OpenAI(
            base_url=OPENROUTER_BASE_URL,
            api_key=api_key,
            default_headers={"X-Title": "Institut de l'Excellence Audiobooks"},
        )
        clean_model = clean_model_override or OPENROUTER_CLEAN_MODEL
    else:
        if not os.environ.get("OPENAI_API_KEY"):
            return text
        client = OpenAI()
        clean_model = clean_model_override or OPENAI_CLEAN_MODEL

    blocks = split_text_chunks(text, max_chars=3600)
    repaired_blocks: list[str] = []
    clean_dir = cache_dir / "clean_blocks"
    clean_dir.mkdir(parents=True, exist_ok=True)

    if lang == "ar":
        system_prompt = (
            "أنت مدقق نصي لتحضير الكتب الصوتية من ملفات PDF عربية. "
            "مهمتك الوحيدة هي إصلاح أخطاء الاستخراج من الـ PDF (مثل الحروف المفقودة أو المكررة خطأً "
            "كالهمزات واللام مثل 'انّبيّ' -> 'النّبيّ' أو 'اللْكير' -> 'الْكير' أو 'بداء' -> 'بأداء' "
            "والمسافات المكسورة داخل الكلمات، وإزالة بقايا أرقام الصفحات أو العناوين المتكررة في الرأس/التذييل). "
            "قواعد صارمة لا تُخالف: لا تلخّص أبداً، لا تحذف أي جملة أو فكرة، لا تُضف تعليقات من عندك، "
            "أعد النص العربي المصحح كاملاً وجاهزاً للقراءة الصوتية فقط."
        )
    else:
        system_prompt = (
            "Tu es un préparateur de texte pour livre audio à partir d'une extraction PDF française. "
            "Ta seule mission : corriger les artefacts d'extraction PDF (mots coupés, espaces cassés, "
            "restes de numéros de page, en-têtes/pieds de page résiduels, références techniques de notes de bas de page, "
            "ou courtes citations arabes cassées). "
            "Règles absolues : NE JAMAIS résumer, NE JAMAIS supprimer une phrase ou un paragraphe de l'auteur, "
            "NE JAMAIS ajouter de commentaire. Retourne uniquement le texte intégral propre, prêt à être lu à voix haute."
        )

    repaired_blocks: list[str] = [""] * len(blocks)
    todo_clean: list[tuple[int, str, Path]] = []
    for i, block in enumerate(blocks):
        cached = clean_dir / f"block_{i:04d}.txt"
        if cached.is_file():
            repaired_blocks[i] = cached.read_text(encoding="utf-8")
        else:
            todo_clean.append((i, block, cached))

    def _clean_one(i: int, block: str, cached: Path) -> tuple[int, str]:
        for attempt in range(1, 4):
            try:
                resp = client.chat.completions.create(
                    model=clean_model,
                    temperature=0.0,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": block},
                    ],
                )
                out = (resp.choices[0].message.content or "").strip()
                ratio = len(out) / max(1, len(block))
                if not out or ratio < 0.65 or ratio > 1.35:
                    out = block
                cached.write_text(out, encoding="utf-8")
                return i, out
            except Exception as exc:
                if attempt >= 3:
                    print(
                        f"  [AVERTISSEMENT] nettoyage bloc {i + 1} échoué ({exc}) -> texte déterministe conservé.",
                        file=sys.stderr,
                        flush=True,
                    )
                    cached.write_text(block, encoding="utf-8")
                    return i, block
                time.sleep(2 ** attempt)
        return i, block

    if todo_clean:
        w = max(1, min(workers, len(todo_clean)))
        print(f"  [Nettoyage PDF] {len(todo_clean)}/{len(blocks)} blocs ({clean_model}, {w} workers)...", flush=True)
        with ThreadPoolExecutor(max_workers=w) as pool:
            futs = [pool.submit(_clean_one, i, b, c) for i, b, c in todo_clean]
            for fut in as_completed(futs):
                idx, txt = fut.result()
                repaired_blocks[idx] = txt

    return "\n\n".join(repaired_blocks) + "\n"


def synthesize_chunk_openrouter(
    text: str,
    lang: str,
    voice: str,
    out_path: Path,
    model: str = OPENROUTER_AUDIO_MODEL,
    strict_ratio: bool = True,
) -> None:
    """Adaptateur OpenRouter audio-output (openai/gpt-audio-mini) via flux PCM16 -> WAV 24kHz mono."""
    from openai import OpenAI

    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError(
            "OPENROUTER_API_KEY introuvable. Définissez la variable d'environnement OPENROUTER_API_KEY "
            "ou ajoutez-la dans le fichier local .env (ignoré par Git)."
        )

    client = OpenAI(
        base_url=OPENROUTER_BASE_URL,
        api_key=api_key,
        default_headers={"X-Title": "Institut de l'Excellence Audiobooks"},
    )
    user_prompt = (
        f"اقرأ حرفياً النص المحصور بين <TEXT> و </TEXT> فقط:\n<TEXT>\n{text}\n</TEXT>"
        if lang == "ar"
        else f"Lis mot pour mot uniquement le contenu entre <TEXTE> et </TEXTE> :\n<TEXTE>\n{text}\n</TEXTE>"
    )
    stream = client.chat.completions.create(
        model=model,
        modalities=["text", "audio"],
        audio={"voice": voice, "format": "pcm16"},
        messages=[
            {"role": "system", "content": OPENROUTER_VERBATIM_PROMPTS[lang]},
            {"role": "user", "content": user_prompt},
        ],
        stream=True,
    )

    pcm_bytes = bytearray()
    transcript_parts: list[str] = []
    for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if not delta:
            continue
        delta_dict = delta.model_dump() if hasattr(delta, "model_dump") else {}
        audio_info = delta_dict.get("audio") or {}
        b64 = audio_info.get("data")
        if b64:
            pcm_bytes.extend(base64.b64decode(b64))
        tr = audio_info.get("transcript")
        if tr:
            transcript_parts.append(tr)

    if len(pcm_bytes) < 2048:
        raise RuntimeError("Flux audio OpenRouter vide ou incomplet.")

    transcript = "".join(transcript_parts).strip()
    if transcript and len(text) >= 60:
        ratio = len(transcript) / max(1, len(text))
        if ratio < 0.58 or ratio > 1.48:
            if strict_ratio:
                raise RuntimeError(f"Écart de fidélité transcription OpenRouter (ratio={ratio:.2f})")
            print(
                f"  [AVERTISSEMENT] écart transcription conservé au dernier essai (ratio={ratio:.2f}).",
                file=sys.stderr,
                flush=True,
            )

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(pcm_bytes)


def synthesize_chunk_openai(
    text: str,
    lang: str,
    voice: str,
    out_path: Path,
    model: str = OPENAI_TTS_MODEL,
) -> None:
    from openai import OpenAI

    client = OpenAI()
    kwargs = {
        "model": model,
        "voice": voice,
        "input": text,
        "response_format": "mp3",
    }
    if model.startswith("gpt-4o-mini-tts"):
        kwargs["instructions"] = VOICE_INSTRUCTIONS[lang]

    with client.audio.speech.with_streaming_response.create(**kwargs) as response:
        response.stream_to_file(out_path)


def synthesize_chunk_mistral(
    text: str,
    lang: str,
    voice_id: str,
    out_path: Path,
    model: str = MISTRAL_TTS_MODEL,
) -> None:
    """Adaptateur Mistral Voxtral TTS (https://api.mistral.ai/v1/audio/speech -> MP3)."""
    api_key = os.environ.get("MISTRAL_API_KEY")
    if not api_key:
        raise RuntimeError(
            "MISTRAL_API_KEY introuvable. Définissez MISTRAL_API_KEY dans l'environnement "
            "ou dans le fichier local .env (ignoré par Git)."
        )
    payload: dict = {
        "model": model,
        "input": text,
        "response_format": "mp3",
    }
    if voice_id:
        payload["voice_id"] = voice_id
    req = urllib.request.Request(
        f"{MISTRAL_BASE_URL}/audio/speech",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        raw = resp.read()
        ctype = resp.headers.get("Content-Type", "")
    if "application/json" in ctype or raw.lstrip().startswith(b"{"):
        data = json.loads(raw.decode("utf-8"))
        b64 = data.get("audio_data") or data.get("audio")
        if not b64:
            raise RuntimeError("Réponse Mistral TTS sans champ audio_data.")
        out_path.write_bytes(base64.b64decode(b64))
    else:
        out_path.write_bytes(raw)


def build_azure_ssml(text: str, voice: str, rate: str = "-4%") -> str:
    """Construit un document SSML valide pour Microsoft Azure AI Speech."""
    parts = voice.split("-")
    xml_lang = f"{parts[0]}-{parts[1]}" if len(parts) >= 2 else "ar-SA"
    escaped = html_lib.escape(text, quote=False)
    return (
        f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='{xml_lang}'>"
        f"<voice name='{html_lib.escape(voice, quote=True)}'>"
        f"<prosody rate='{html_lib.escape(rate, quote=True)}'>{escaped}</prosody>"
        f"</voice></speak>"
    )


def synthesize_chunk_azure(
    text: str,
    lang: str,
    voice: str,
    out_path: Path,
    region: str = "",
    rate: str = "-4%",
) -> None:
    """Adaptateur officiel Microsoft Azure AI Speech (REST SSML -> MP3 24kHz mono)."""
    api_key = os.environ.get("AZURE_SPEECH_KEY")
    eff_region = (region or os.environ.get("AZURE_SPEECH_REGION") or AZURE_DEFAULT_REGION).strip()
    if not api_key:
        raise RuntimeError(
            "AZURE_SPEECH_KEY introuvable. Définissez AZURE_SPEECH_KEY (et AZURE_SPEECH_REGION) "
            "dans l'environnement ou dans le fichier local .env (ignoré par Git)."
        )
    ssml = build_azure_ssml(text, voice, rate=rate)
    url = f"https://{eff_region}.tts.speech.microsoft.com/cognitiveservices/v1"
    req = urllib.request.Request(
        url,
        data=ssml.encode("utf-8"),
        headers={
            "Ocp-Apim-Subscription-Key": api_key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "audio-24khz-96kbitrate-mono-mp3",
            "User-Agent": "InstitutExcellenceAudiobooks",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        out_path.write_bytes(resp.read())


def synthesize_chunk_edge(
    text: str,
    lang: str,
    voice: str,
    out_path: Path,
    rate: str = "-4%",
) -> None:
    """Adaptateur voix neurales Microsoft via edge-tts (idéal pour audition/tests locaux)."""
    import edge_tts

    async def _run() -> None:
        comm = edge_tts.Communicate(text, voice=voice, rate=rate)
        await comm.save(str(out_path))

    asyncio.run(_run())


def synthesize_chunk_gemini(
    text: str,
    lang: str,
    voice: str,
    out_path: Path,
    model: str = GEMINI_TTS_MODEL,
) -> None:
    """Adaptateur Gemini 3.8 Flash TTS via Interactions API (sortie WAV)."""
    from google import genai

    client = genai.Client(http_options={"api_version": "v1beta"})
    style = (
        "calm, clear, warm French audiobook narrator with careful pronunciation of Arabic terms"
        if lang == "fr"
        else "calm, dignified, clear Modern Standard Arabic audiobook narrator"
    )
    interaction = client.interactions.create(
        model=model,
        input=[
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": text,
                        "annotations": [
                            {
                                "type": "speech_metadata",
                                "style": style,
                            }
                        ],
                    }
                ],
            }
        ],
        response_format={"type": "audio"},
        generation_config={"speech_config": [{"voice": voice}]},
    )
    out_path.write_bytes(base64.b64decode(interaction.output_audio.data))


def synthesize_with_retry(
    provider: str,
    text: str,
    lang: str,
    voice: str,
    out_path: Path,
    openrouter_model: str = OPENROUTER_AUDIO_MODEL,
    mistral_model: str = MISTRAL_TTS_MODEL,
    azure_region: str = "",
    speech_rate: str = "-4%",
    max_retries: int = 4,
) -> None:
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    for attempt in range(1, max_retries + 1):
        try:
            if provider == "openai":
                synthesize_chunk_openai(text, lang, voice, tmp_path)
            elif provider == "openrouter":
                synthesize_chunk_openrouter(
                    text,
                    lang,
                    voice,
                    tmp_path,
                    model=openrouter_model,
                    strict_ratio=(attempt < max_retries),
                )
            elif provider == "mistral":
                synthesize_chunk_mistral(text, lang, voice, tmp_path, model=mistral_model)
            elif provider == "azure":
                synthesize_chunk_azure(text, lang, voice, tmp_path, region=azure_region, rate=speech_rate)
            elif provider == "edge":
                synthesize_chunk_edge(text, lang, voice, tmp_path, rate=speech_rate)
            elif provider == "gemini":
                synthesize_chunk_gemini(text, lang, voice, tmp_path)
            else:
                raise ValueError(f"Provider TTS inconnu : {provider}")
            if tmp_path.stat().st_size < 512:
                raise RuntimeError("Segment audio généré vide ou trop petit.")
            tmp_path.replace(out_path)
            return
        except Exception as exc:
            if tmp_path.exists():
                tmp_path.unlink()
            if attempt >= max_retries:
                raise
            wait_s = 2 ** attempt
            print(
                f"  [Retry {attempt}/{max_retries}] erreur TTS ({exc}), attente {wait_s}s...",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(wait_s)


def merge_chunks_to_mp3(
    chunk_files: list[Path],
    output_mp3: Path,
    book: dict,
    lang: str,
    pause_ms: int = 350,
) -> float:
    """Assemble les segments avec une courte pause naturelle et encode en MP3 64 kbps mono 24 kHz."""
    ffmpeg = get_ffmpeg_exe()
    work_dir = chunk_files[0].parent
    silence_file = work_dir / f"silence_{pause_ms}ms.wav"
    if not silence_file.is_file():
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=24000:cl=mono",
                "-t",
                f"{pause_ms / 1000:.3f}",
                "-c:a",
                "pcm_s16le",
                str(silence_file),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    # Normalise chaque segment en WAV 24kHz mono pour une concaténation sans clic ni décalage VBR.
    wav_list_path = work_dir / "concat_list.txt"
    entries: list[str] = []
    for idx, ch in enumerate(chunk_files):
        wav_path = ch.with_suffix(".norm.wav")
        if not wav_path.is_file():
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-i",
                    str(ch),
                    "-ac",
                    "1",
                    "-ar",
                    "24000",
                    "-c:a",
                    "pcm_s16le",
                    str(wav_path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        safe_wav = str(wav_path.resolve()).replace("'", "'\\''")
        entries.append(f"file '{safe_wav}'")
        if idx < len(chunk_files) - 1:
            safe_sil = str(silence_file.resolve()).replace("'", "'\\''")
            entries.append(f"file '{safe_sil}'")

    wav_list_path.write_text("\n".join(entries) + "\n", encoding="utf-8")

    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    titre = str(book.get("titre") or book["slug"])
    auteur = str(book.get("auteur") or "Institut de l'Excellence")
    album = str(book.get("collection") or "Institut de l'Excellence")

    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(wav_list_path),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-metadata",
            f"title={titre}",
            "-metadata",
            f"artist={auteur}",
            "-metadata",
            f"album={album}",
            "-metadata",
            f"language={'ara' if lang == 'ar' else 'fra'}",
            str(output_mp3),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return probe_duration_seconds(output_mp3, ffmpeg)


def probe_duration_seconds(audio_path: Path, ffmpeg: str) -> float:
    res = subprocess.run(
        [ffmpeg, "-i", str(audio_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if not m:
        return 0.0
    h, mn, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h * 3600 + mn * 60 + s


def format_duration_label(seconds: float, lang: str) -> str:
    total_min = max(1, round(seconds / 60))
    hours, mins = divmod(total_min, 60)
    if lang == "ar":
        if hours:
            return f"{hours} س {mins:02d} د"
        return f"{mins} دقيقة"
    if hours:
        return f"{hours} h {mins:02d}"
    return f"{mins} min"


def upload_to_github_release(mp3_path: Path, repo: str, tag: str) -> str:
    """Crée la release GitHub si absente et téléverse le MP3."""
    if not shutil.which("gh"):
        raise RuntimeError("GitHub CLI (gh) introuvable.")
    view = subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo],
        capture_output=True,
        text=True,
    )
    if view.returncode != 0:
        subprocess.run(
            [
                "gh",
                "release",
                "create",
                tag,
                "--repo",
                repo,
                "--title",
                "Livres audio — Institut de l'Excellence",
                "--notes",
                "Versions audio MP3 (FR & AR) des ouvrages en accès libre de l'Institut de l'Excellence.",
            ],
            check=True,
        )
    subprocess.run(
        ["gh", "release", "upload", tag, str(mp3_path), "--repo", repo, "--clobber"],
        check=True,
    )
    return f"https://github.com/{repo}/releases/download/{tag}/{mp3_path.name}"


def process_book(book: dict, args: argparse.Namespace) -> dict | None:
    slug = book["slug"]
    lang = detect_book_lang(book)
    pdf_path = ROOT / book["pdf"]
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF introuvable : {pdf_path}")

    cache_dir = CACHE_ROOT / slug
    cache_dir.mkdir(parents=True, exist_ok=True)
    narration_path = cache_dir / "narration.txt"

    print(f"\n=== [{lang.upper()}] {book['titre']} ({slug}) ===", flush=True)
    if narration_path.is_file() and not args.force_extract:
        narration_text = narration_path.read_text(encoding="utf-8")
        print(f"  Texte chargé depuis le cache ({len(narration_text):,} car.).", flush=True)
    else:
        raw_pages = extract_pdf_pages(pdf_path)
        det_text = clean_extracted_pages(raw_pages, lang, book)
        (cache_dir / "raw_clean.txt").write_text(det_text, encoding="utf-8")
        if args.no_llm_clean:
            narration_text = det_text
        else:
            narration_text = llm_repair_narration_text(
                det_text,
                lang,
                cache_dir,
                provider=args.provider,
                clean_model_override=args.clean_model,
                workers=args.workers,
            )
        narration_path.write_text(narration_text, encoding="utf-8")
        print(f"  Texte préparé : {len(narration_text):,} caractères.", flush=True)

    chunk_limit = min(args.chunk_size, 1100) if args.provider == "openrouter" else args.chunk_size
    chunks = split_text_chunks(narration_text, max_chars=chunk_limit)
    est_min = len(narration_text) / (750 if lang == "ar" else 900)
    print(f"  Segments TTS : {len(chunks)} (durée estimée ~{est_min:.1f} min).", flush=True)

    if args.dry_run:
        return None

    provider = args.provider
    if provider == "openai":
        voice = args.voice_ar if lang == "ar" else args.voice_fr
        ext = ".mp3"
        voice_label = f"OpenAI {voice.capitalize()}"
    elif provider == "openrouter":
        voice = args.voice_ar if lang == "ar" else args.voice_fr
        ext = ".wav"
        short_m = args.openrouter_model.split("/")[-1]
        voice_label = f"OpenRouter {short_m} ({voice.capitalize()})"
    elif provider == "mistral":
        voice = args.mistral_voice_ar if lang == "ar" else args.mistral_voice_fr
        ext = ".mp3"
        voice_label = f"Mistral Voxtral ({voice or 'default'})"
    elif provider in ("azure", "edge"):
        voice = args.azure_voice_ar if lang == "ar" else args.azure_voice_fr
        ext = ".mp3"
        voice_label = f"Azure Neural ({voice})"
    else:
        voice = args.gemini_voice_ar if lang == "ar" else args.gemini_voice_fr
        ext = ".wav"
        voice_label = f"Gemini {voice}"

    voice_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", voice or "default")
    model_slug = (
        "_" + re.sub(r"[^a-zA-Z0-9_-]+", "_", args.openrouter_model.split("/")[-1])
        if provider == "openrouter" and args.openrouter_model != OPENROUTER_AUDIO_MODEL
        else ""
    )
    chunks_dir = cache_dir / f"chunks_{provider}{model_slug}_{voice_slug}"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    chunk_files: list[Path] = [chunks_dir / f"chunk_{idx:04d}{ext}" for idx in range(len(chunks))]
    todo = [
        (idx, chunks[idx], chunk_files[idx])
        for idx in range(len(chunks))
        if not chunk_files[idx].is_file() or args.force
    ]
    if todo:
        workers = max(1, min(args.workers, len(todo)))
        print(f"  [TTS {provider}/{voice or 'default'}] génération de {len(todo)}/{len(chunks)} segments ({workers} workers)...", flush=True)
        done_count = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(
                    synthesize_with_retry,
                    provider,
                    chunk_text,
                    lang,
                    voice,
                    chunk_file,
                    args.openrouter_model,
                    args.mistral_model,
                    args.azure_region,
                    args.speech_rate,
                ): idx
                for idx, chunk_text, chunk_file in todo
            }
            for fut in as_completed(futs):
                idx = futs[fut]
                fut.result()
                done_count += 1
                if done_count % 5 == 0 or done_count == len(todo):
                    print(f"  [TTS {provider}/{voice or 'default'}] {done_count}/{len(todo)} segments terminés.", flush=True)

    output_mp3 = OUT_ROOT / f"{slug}.mp3"
    print(f"  [Assemblage MP3] fusion & normalisation ({len(chunk_files)} segments)...", flush=True)
    duration_sec = merge_chunks_to_mp3(chunk_files, output_mp3, book, lang)
    size_mb = round(output_mp3.stat().st_size / (1024 * 1024), 2)
    duree_label = format_duration_label(duration_sec, lang)
    print(
        f"  [OK] {output_mp3.name} — {duree_label} ({round(duration_sec)} s, {size_mb} Mo).",
        flush=True,
    )

    if args.upload_release:
        audio_url = upload_to_github_release(output_mp3, args.repo, args.release_tag)
    elif args.audio_base_url:
        audio_url = f"{args.audio_base_url.rstrip('/')}/{output_mp3.name}"
    else:
        audio_url = f"https://github.com/{args.repo}/releases/download/{args.release_tag}/{output_mp3.name}"

    return {
        "url": audio_url,
        "duree_sec": round(duration_sec),
        "duree": duree_label,
        "langue": "ar-SA" if lang == "ar" else "fr-FR",
        "voix": voice_label,
        "taille_mo": size_mb,
    }


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Générateur de livres audio FR/AR (Institut de l'Excellence).")
    p.add_argument("--slug", action="append", help="Slug d'un livre à traiter (répétable).")
    p.add_argument("--all", action="store_true", help="Traiter tous les livres gratuits sans audio.")
    p.add_argument("--provider", choices=("openrouter", "azure", "edge", "mistral", "openai", "gemini"), default="openrouter")
    p.add_argument("--openrouter-model", default=OPENROUTER_AUDIO_MODEL, help="Modèle audio OpenRouter (défaut: openai/gpt-audio-mini).")
    p.add_argument("--azure-region", default="", help="Région Azure Speech (défaut: AZURE_SPEECH_REGION ou francecentral).")
    p.add_argument("--azure-voice-fr", default=AZURE_DEFAULT_VOICE_FR, help="Voix Azure Neural FR (défaut: fr-FR-HenriNeural).")
    p.add_argument("--azure-voice-ar", default=AZURE_DEFAULT_VOICE_AR, help="Voix Azure Neural AR Fusha (défaut: ar-SA-HamedNeural).")
    p.add_argument("--speech-rate", default="-4%", help="Vitesse SSML Azure/Edge (défaut: -4%% pour narration posée).")
    p.add_argument("--lang", choices=("all", "fr", "ar"), default="all", help="Filtrer --all par langue (fr ou ar).")
    p.add_argument("--mistral-model", default=MISTRAL_TTS_MODEL, help="Modèle Mistral TTS (défaut: voxtral-mini-tts-3-0).")
    p.add_argument("--mistral-voice-fr", default="", help="voice_id Mistral Voxtral FR (préréglé ou cloné).")
    p.add_argument("--mistral-voice-ar", default="", help="voice_id Mistral Voxtral AR (préréglé ou cloné).")
    p.add_argument("--clean-model", default="", help="Surcharge du modèle de nettoyage PDF (défaut OpenRouter: mistralai/mistral-small-3.2-24b-instruct).")
    p.add_argument("--voice-fr", default="onyx", help="Voix OpenAI pour le français (défaut: onyx).")
    p.add_argument("--voice-ar", default="onyx", help="Voix OpenAI pour l'arabe (défaut: onyx).")
    p.add_argument("--gemini-voice-fr", default="Charon", help="Voix Gemini FR.")
    p.add_argument("--gemini-voice-ar", default="Charon", help="Voix Gemini AR.")
    p.add_argument("--chunk-size", type=int, default=1600, help="Taille max d'un segment TTS (car.).")
    p.add_argument("--workers", type=int, default=4, help="Nombre d'appels TTS en parallèle (défaut: 4).")
    p.add_argument("--repo", default=DEFAULT_REPO, help="Dépôt GitHub cible pour les Releases.")
    p.add_argument("--release-tag", default=DEFAULT_RELEASE_TAG, help="Tag GitHub Release (défaut: audio-v1).")
    p.add_argument("--audio-base-url", default="", help="URL de base personnalisée (ex. Cloudflare R2).")
    p.add_argument("--upload-release", action="store_true", help="Téléverser le MP3 vers GitHub Releases.")
    p.add_argument("--update-catalog", action="store_true", help="Enregistrer les métadonnées audio dans livres.json.")
    p.add_argument("--no-llm-clean", action="store_true", help="Désactiver la réparation PDF via gpt-4o-mini.")
    p.add_argument("--force", action="store_true", help="Régénérer les segments TTS existants.")
    p.add_argument("--force-extract", action="store_true", help="Ré-extraire le texte PDF.")
    p.add_argument("--dry-run", action="store_true", help="Préparer le texte et estimer sans appeler le TTS.")
    return p.parse_args(list(argv) if argv is not None else None)


def main(argv: Iterable[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_local_dotenv()
    args = parse_args(argv)
    books = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    by_slug = {b["slug"]: b for b in books}

    targets: list[dict] = []
    if args.slug:
        for s in args.slug:
            if s not in by_slug:
                print(f"[ERREUR] Slug introuvable dans livres.json : {s}", file=sys.stderr)
                return 2
            targets.append(by_slug[s])
    elif args.all:
        targets = sorted(
            [
                b
                for b in books
                if not is_paid_book(b)
                and b.get("pdf")
                and (args.force or not b.get("audio"))
                and (args.lang == "all" or detect_book_lang(b) == args.lang)
            ],
            key=lambda b: int(b.get("pages") or 0),
        )
    else:
        print("Spécifiez --slug <slug> ou --all (utilisez --help pour les options).", file=sys.stderr)
        return 2

    updated = False
    ok_count = 0
    failed: list[tuple[str, str]] = []
    for idx_b, book in enumerate(targets, 1):
        print(f"\n[{idx_b}/{len(targets)}] Traitement de {book['slug']}...", flush=True)
        try:
            audio_meta = process_book(book, args)
            if audio_meta and args.update_catalog:
                book["audio"] = audio_meta
                updated = True
                CATALOG_PATH.write_text(
                    json.dumps(books, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                print(f"  [Catalogue] livres.json mis à jour pour {book['slug']}.", flush=True)
            ok_count += 1
        except Exception as exc:
            failed.append((book["slug"], str(exc)))
            print(f"  [ERREUR] {book['slug']} : {exc}", file=sys.stderr, flush=True)
            if "insufficient" in str(exc).lower() or "402" in str(exc) or "credit" in str(exc).lower():
                print("  [STOP] Solde/quota API atteint — arrêt propre du lot (progression sauvegardée).", file=sys.stderr, flush=True)
                break

    print(f"\n=== RÉSUMÉ LOT : {ok_count}/{len(targets)} réussis, {len(failed)} échecs ===", flush=True)
    for s, err in failed:
        print(f"  - Échec {s}: {err}", file=sys.stderr, flush=True)
    if updated:
        print("\nRelancez `python build.py --site-url https://institutdelexcellence.vercel.app` pour régénérer les pages.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
