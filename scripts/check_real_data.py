"""Vérifie la disponibilité des sources de données réelles (sans paiement)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

checks = []

# LLM local
try:
    import urllib.request
    urllib.request.urlopen("http://localhost:1234/v1/models", timeout=3)
    checks.append(("LLM local (localhost:1234)", "OK"))
except Exception:
    checks.append(("LLM local (localhost:1234)", "indisponible — lancez LM Studio/llama.cpp"))

# pytrends
try:
    import pytrends
    checks.append(("pytrends", "installé"))
except Exception:
    checks.append(("pytrends", "manquant — pip install pytrends"))

# edge-tts
try:
    import edge_tts
    checks.append(("edge-tts", "installé"))
except Exception:
    checks.append(("edge-tts", "manquant — pip install edge-tts"))

# ffmpeg
import shutil
checks.append(("ffmpeg", "OK" if shutil.which("ffmpeg") else "manquant — installez FFmpeg"))

# clés
for k in ["GROQ_API_KEY", "OPENROUTER_API_KEY", "YOUTUBE_API_KEY", "TIKTOK_ACCESS_TOKEN"]:
    v = os.getenv(k, "")
    checks.append((k, "renseigné" if v else "vide (optionnel)"))

for name, status in checks:
    print(f"{name:32s} : {status}")
PY