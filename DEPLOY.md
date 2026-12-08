# Déploiement gratuit d'AutoStudio (Render)

Objectif : obtenir un **lien public HTTPS** sans payer, avec le backend Python (FastAPI) complet.

## 1. Hébergeur choisi : Render (plan Free)
- URL : https://render.com
- Créez un compte gratuit (email ou GitHub).
- Aucune carte bancaire requise pour le plan Free.
- Limite : le service s'endort après 15 min d'inactivité (réveil ~30-60 s). Le disque est éphémère (SQLite/vidéos réinitialisés à chaque redéploiement).

## 2. Préparer le dépôt GitHub
1. Créez un repo GitHub (public ou privé).
2. Poussez le projet **sans** `.env`, `data/`, `logs/`, `output/`, vidéos.
3. Vérifiez que `Dockerfile`, `render.yaml`, `requirements.txt` sont bien présents.

## 3. Déployer sur Render
1. Render → **New +** → **Blueprint**.
2. Connectez votre repo GitHub.
3. Render détecte `render.yaml` et crée le service `autostudio`.
4. Dans l'onglet **Environment**, renseignez les variables secrètes (voir section 4).
5. Cliquez **Apply** / **Deploy**.
6. Le lien public apparaît : `https://autostudio-xxxx.onrender.com`.

## 4. Variables d'environnement (toutes gratuites)
Renseignez-les dans Render → Service → Environment.

### Obligatoire
| Variable | Valeur | Comment l'obtenir |
|---|---|---|
| `AUTOSTUDIO_MASTER_KEY` | clé Fernet | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` (local) |
| `APP_BASE_URL` | `https://<votre-service>.onrender.com` | URL donnée par Render après déploiement |
| `DATABASE_URL` | `sqlite:///./data/autostudio.db` | déjà dans render.yaml |

### LLM (au moins un, gratuit)
| Variable | Où l'obtenir gratuitement |
|---|---|
| `GROQ_API_KEY` | https://console.groq.com/keys → créer une clé API (quota gratuit) |
| `OPENROUTER_API_KEY` | https://openrouter.ai/keys → utiliser uniquement des modèles `:free` |

Alternative 0 € sans clé : lancez LM Studio / llama.cpp en local (non applicable sur Render ; sur Render, utilisez Groq/OpenRouter gratuits).

### YouTube (gratuit, quota 10 000 unités/jour)
1. https://console.cloud.google.com → créer un projet.
2. Activer **YouTube Data API v3**.
3. Identifiants → OAuth 2.0 (application Web) + clé API.
4. Variables :
   - `YOUTUBE_API_KEY`
   - `YOUTUBE_CLIENT_ID`
   - `YOUTUBE_CLIENT_SECRET`
5. Refresh token : effectuez le flow OAuth une fois en local avec `APP_BASE_URL=http://localhost:3000`, puis copiez le token dans `YOUTUBE_REFRESH_TOKEN`.
6. Callback à autoriser dans Google Cloud : `https://<votre-service>.onrender.com/auth/youtube/callback`

### TikTok (gratuit, audit requis pour public)
1. https://developers.tiktok.com → créer une app.
2. Demander les scopes `video.upload`, `video.publish`.
3. Soumettre la demande d'audit (review) pour passer de SELF_ONLY à public.
4. Variables :
   - `TIKTOK_CLIENT_KEY`
   - `TIKTOK_CLIENT_SECRET`
   - `TIKTOK_ACCESS_TOKEN`
5. Callback : `https://<votre-service>.onrender.com/auth/tiktok/callback`

### Facebook (gratuit)
1. https://developers.facebook.com → créer une app.
2. Variables :
   - `FACEBOOK_APP_ID`
   - `FACEBOOK_APP_SECRET`
   - `FACEBOOK_PAGE_ID`
   - `FACEBOOK_PAGE_ACCESS_TOKEN`
3. Callback : `https://<votre-service>.onrender.com/auth/facebook/callback`

## 5. Vérifier après déploiement
- `https://<votre-service>.onrender.com/health` doit répondre `{"status":"ok","app":"AutoStudio"}`.
- Créer un compte, un projet, lancer une génération.
- Durée vidéo attendue : ≥ 50 s (le moteur étend automatiquement).

## 6. Limites du plan gratuit (à connaître)
- Service endormi après 15 min d'inactivité (premier accès lent).
- Disque éphémère : SQLite et vidéos sont perdus à chaque redéploiement.
- Pour la persistance, migrer vers Postgres (Render propose un Postgres gratuit 90 jours) ou utiliser Fly.io avec volume.

## 7. Alternative : Fly.io (persistance gratuite)
Si vous voulez garder les données entre redéploiements sans payer, dites-le et je prépare un `fly.toml` + volume.