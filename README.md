# AutoStudio

Plateforme multi-agents open-source de création et publication de contenu pour **YouTube Shorts** et **TikTok**. Budget : 0 € (outils gratuits ou locaux).

## Deux modes

1. **Mode Créateur** : l'utilisateur donne une niche, le système gère un compte de A à Z.
2. **Mode Marque** : un client fournit son identité (nom, ton, couleurs, produits, public). Le système crée un avatar/mascotte cohérent et produit ses contenus. Chaque client connecte son propre compte via OAuth.

## Agents

Le **Réalisateur** orchestre et valide chaque étape (max 2 itérations) : Veille tendances, Stratège, Scénariste, DA & Avatar, Voix, Visuel & Monteur, SEO, Conformité, Publieur, Analyste.

## Stack

Python, FastAPI, SQLite, APScheduler, LLM abstrait (OpenAI-compatible), FFmpeg, MoviePy, faster-whisper, edge-tts, pytrends, YouTube Data API, TikTok Content Posting API.

## Installation

### 1. Prérequis

- Python 3.10+
- FFmpeg installé et dans le PATH (`ffmpeg -version`)
- (Optionnel) GPU + CUDA pour Stable Diffusion local
- (Optionnel) Serveur LLM local : **LM Studio** ou **llama.cpp** sur `http://localhost:1234/v1`

```bash
# Windows (choco) / Linux
# ffmpeg : https://ffmpeg.org/download.html
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/Mac:
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configuration

```bash
cp .env.example .env
# Éditez .env : clés LLM, YouTube, TikTok, AUTOSTUDIO_MASTER_KEY
```

Générer la clé maître :
```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### 3. Google Cloud (YouTube)

1. Créez un projet sur https://console.cloud.google.com
2. Activez **YouTube Data API v3**.
3. Créez des identifiants OAuth 2.0 (application Web) + une clé API.
4. Renseignez `YOUTUBE_API_KEY`, `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` dans `.env`.
   - Obtenir le refresh token via le flow OAuth (scope `youtube.upload`).
5. Quota : 100 uploads/jour par défaut.

### 4. App TikTok

1. Créez une app sur https://developers.tiktok.com
2. Demandez les scopes `video.upload`, `video.publish`.
3. Soumettez une demande d'audit (review) pour passer de SELF_ONLY à public.
4. En attendant l'audit, le contenu est envoyé en **brouillon/privé** et l'utilisateur est notifié.
5. Renseignez `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_ACCESS_TOKEN`.

### 5. Ollama/LLM local

⚠️ **Ollama n'est pas utilisé.** Utilisez un serveur compatible OpenAI :
- **LM Studio** : chargez un modèle, démarrez le serveur local sur le port 1234.
- **llama.cpp** : `llama-server -m model.gguf --port 1234`.

Secours (optionnels, gratuits) : Groq (clé API) et OpenRouter (modèles `:free`).

### 6. FFmpeg / GPU

- FFmpeg requis pour le montage.
- Stable Diffusion local (optionnel) : `pip install diffusers torch` + GPU CUDA. Sinon, avatar placeholder.

### 7. Lancer

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Ouvrez http://127.0.0.1:8000

### 8. Docker

```bash
docker compose up --build
```

## Cadence

Configurable dans `config.yaml` (défaut 5 vidéos/jour/plateforme, max 20, répartition équilibrée). Garde-fous : diversité minimale des formats, arrêt automatique si rétention chute ou avertissement plateforme.

## Données réelles (sans abonnement)

AutoStudio fonctionne avec des données réelles dès que les clés gratuites sont renseignées dans `.env`. Aucun service payant n'est requis.

- **LLM local (0 €)** : LM Studio ou llama.cpp sur `http://localhost:1234/v1`. Aucune clé.
- **Groq (gratuit)** : https://console.groq.com/keys → créer une clé API gratuite (quota).
- **OpenRouter (gratuit)** : https://openrouter.ai/keys → utiliser uniquement des modèles `:free`.
- **YouTube Data API (gratuit)** : Google Cloud Console → activer *YouTube Data API v3* → créer des identifiants OAuth 2.0 + clé API. Quota 10 000 unités/jour.
- **TikTok (gratuit, audit)** : https://developers.tiktok.com → créer une app → demander l'audit. En attendant, mode `SELF_ONLY` (brouillon/privé).
- **Tendances sans clé** : pytrends (Google Trends) — déjà dans `requirements.txt`.
- **Voix** : edge-tts (gratuit) / Piper (local).
- **Images** : Stable Diffusion local (gratuit) ou placeholder.
- **Musique libre** : Pixabay Music, Incompetech, Free Music Archive (télécharger manuellement dans `data/music/`).

### Vérifier les sources de données réelles

```bash
py -3 scripts/check_real_data.py
```

## Tests

```bash
pytest -q
```

## Pages légales

`/legal/privacy` et `/legal/terms` — nécessaires à l'audit TikTok.

## Licence

MIT (open-source). Budget 0 €.
