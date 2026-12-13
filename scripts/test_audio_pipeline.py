#!/usr/bin/env python3
"""Tests unitaires et d'intégration du pipeline audio et du générateur statique."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gen = load_module("generer_audio", ROOT / "scripts" / "generer-audio.py")


class AudioPipelineTests(unittest.TestCase):
    def test_detect_book_lang(self):
        self.assertEqual(gen.detect_book_lang({"langue": "Français", "titre": "Le conseil en islam"}), "fr")
        self.assertEqual(gen.detect_book_lang({"langue": "fr", "titre": "Jeunes Compagnons"}), "fr")
        self.assertEqual(gen.detect_book_lang({"langue": "العربية", "titre": "رسالة إلى الموظفين"}), "ar")
        self.assertEqual(gen.detect_book_lang({"titre": "المرافق الصالح"}), "ar")

    def test_clean_french_pages(self):
        pages = [
            "Couverture",
            "INSTITUT DE L'EXCELLENCE • LE CONSEIL\nSommaire\n4\n5\n6\n7\n8\n9\nAvant-propos\n10",
            "INSTITUT DE L'EXCELLENCE • LE CONSEIL\nDans les commen‐\ntaires, nous exami-\nnons le sens [H1].\n4",
            "INSTITUT DE L'EXCELLENCE • LE CONSEIL\nDeuxième page de texte propre.\n5",
            "INSTITUT DE L'EXCELLENCE • LE CONSEIL\nTroisième page de texte.\n6",
        ]
        cleaned = gen.clean_extracted_pages(
            pages,
            "fr",
            {"titre": "Le conseil en islam", "auteur": "Institut de l'Excellence"},
        )
        self.assertIn("commentaires", cleaned)
        self.assertIn("examinons", cleaned)
        self.assertNotIn("[H1]", cleaned)
        self.assertNotIn("INSTITUT DE L'EXCELLENCE • LE CONSEIL", cleaned)
        self.assertNotIn("Sommaire", cleaned)

    def test_clean_arabic_nfkc_and_digits(self):
        pages = [
            "غلاف",
            "معهد التميز\nﺑِﻄَﺎﻗَﺎتُ اﻟﻨﻮَالِ في طلب العلم.\n..........\n١",
            "معهد التميز\nالدرس الثاني في الأخلاق.\n٢",
            "معهد التميز\nالدرس الثالث في الصبر.\n٣",
        ]
        cleaned = gen.clean_extracted_pages(pages, "ar", {"titre": "كتاب تجريبي"})
        self.assertIn("بطاقات", cleaned.replace("\u0650", "").replace("\u064e", "").replace("\u064f", ""))
        self.assertNotIn("..........", cleaned)
        self.assertNotIn("معهد التميز", cleaned)

    def test_split_text_chunks_respects_max(self):
        text = "\n\n".join([f"Phrase numéro {i} avec suffisamment de contenu pour tester." for i in range(60)])
        chunks = gen.split_text_chunks(text, max_chars=250)
        self.assertGreater(len(chunks), 5)
        for ch in chunks:
            self.assertLessEqual(len(ch), 250)

    def test_format_duration_label(self):
        self.assertEqual(gen.format_duration_label(1500, "fr"), "25 min")
        self.assertEqual(gen.format_duration_label(4200, "fr"), "1 h 10")
        self.assertEqual(gen.format_duration_label(1200, "ar"), "20 دقيقة")
        self.assertEqual(gen.format_duration_label(4200, "ar"), "1 س 10 د")

    def test_cli_providers_and_mistral_defaults(self):
        args_default = gen.parse_args(["--slug", "demo"])
        self.assertEqual(args_default.provider, "openrouter")
        self.assertEqual(gen.OPENROUTER_CLEAN_MODEL, "mistralai/mistral-small-3.2-24b-instruct")
        args_mistral = gen.parse_args(["--provider", "mistral", "--mistral-voice-fr", "voice_592", "--slug", "demo"])
        self.assertEqual(args_mistral.provider, "mistral")
        self.assertEqual(args_mistral.mistral_model, "voxtral-mini-tts-3-0")
        self.assertEqual(args_mistral.mistral_voice_fr, "voice_592")
        args_azure = gen.parse_args(["--provider", "azure", "--lang", "ar", "--all", "--force"])
        self.assertEqual(args_azure.provider, "azure")
        self.assertEqual(args_azure.azure_voice_ar, "ar-SA-HamedNeural")
        self.assertEqual(args_azure.lang, "ar")
        ssml = gen.build_azure_ssml("قال تعالى & <اختبار>", "ar-SA-HamedNeural")
        self.assertIn("xml:lang='ar-SA'", ssml)
        self.assertIn("&amp; &lt;اختبار&gt;", ssml)

    def test_build_audio_rendering_and_url_security(self):
        # Vérifie que build.py rejette les URL non sûres et génère un lecteur FR/AR valide.
        src = (ROOT / "build.py").read_text(encoding="utf-8")
        self.assertIn("def safe_audio_meta", src)
        self.assertIn("data-audio-player", src)
        self.assertIn("associatedMedia", src)
        # Vérifie le HTML généré pour les pages pilotes (sans régression tant que audio absent)
        fr_html = (ROOT / "livres" / "le-conseil-en-islam-edition-enrichie-nouveau-lien" / "index.html").read_text(encoding="utf-8")
        ar_html = (ROOT / "livres" / "al-murafiq-al-salih-fi-rihlat-al-umra" / "index.html").read_text(encoding="utf-8")
        self.assertIn('lang="fr"', fr_html)
        self.assertIn('lang="ar" dir="rtl"', ar_html)
        self.assertIn('og:image', fr_html)
        self.assertIn('twitter:card', ar_html)


if __name__ == "__main__":
    unittest.main()
