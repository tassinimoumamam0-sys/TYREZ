"""Agent Publieur : YouTube Data API v3, TikTok Content Posting API, Facebook Graph API.

Utilise uniquement les connexions du projet (aucun service payant). Sans jeton,
la publication est simulée pour que le pipeline reste testable.
"""
from __future__ import annotations

import logging
import os
from typing import Any, Dict

from app.agents.base import Agent
from app.config import env

logger = logging.getLogger(__name__)


class Publisher(Agent):
    name = "publisher"

    def _youtube_upload(self, video_path, title, description, tags, privacy,
                        access_token: str = "", refresh_token: str = "") -> Dict[str, Any]:
        refresh_token = refresh_token or env("YOUTUBE_REFRESH_TOKEN", "")
        if not env("YOUTUBE_CLIENT_ID") or not (refresh_token or access_token):
            logger.info("YouTube OAuth non configuré — publication simulée")
            return {"platform": "youtube", "status": "simulated", "id": "sim_yt_001",
                    "privacy": privacy}
        try:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
            from googleapiclient.http import MediaFileUpload
            if refresh_token:
                creds = Credentials(
                    None, refresh_token=refresh_token,
                    token_uri="https://oauth2.googleapis.com/token",
                    client_id=env("YOUTUBE_CLIENT_ID"),
                    client_secret=env("YOUTUBE_CLIENT_SECRET"),
                )
            else:
                creds = Credentials(access_token)
            youtube = build("youtube", "v3", credentials=creds)
            body = {"snippet": {"title": title, "description": description, "tags": tags},
                    "status": {"privacyStatus": privacy}}
            media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
            request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
            response = request.execute()
            return {"platform": "youtube", "status": "uploaded", "id": response.get("id"),
                    "privacy": privacy}
        except Exception as exc:
            logger.error("YouTube upload erreur: %s", exc)
            return {"platform": "youtube", "status": "failed", "error": str(exc)}

    def _tiktok_upload(self, video_path, title, privacy, token: str = "") -> Dict[str, Any]:
        token = token or env("TIKTOK_ACCESS_TOKEN", "")
        if not token:
            logger.info("TikTok token absent — publication simulée")
            return {"platform": "tiktok", "status": "simulated", "id": "sim_tt_001",
                    "privacy": privacy}
        try:
            import requests
            size = os.path.getsize(video_path)
            init_url = "https://open.tiktokapis.com/v2/post/publish/video/init/"
            headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
            payload = {
                "post_info": {"title": title, "privacy_level": privacy, "disable_duet": False,
                              "disable_comment": False, "disable_stitch": False},
                "source_info": {"source": "FILE_UPLOAD", "video_size": size,
                                "chunk_size": size, "total_chunk_count": 1},
            }
            response = requests.post(init_url, headers=headers, json=payload, timeout=60)
            if response.status_code != 200:
                return {"platform": "tiktok", "status": "failed", "error": response.text[:300]}
            data = response.json().get("data", {})
            with open(video_path, "rb") as handle:
                requests.put(data.get("upload_url"), data=handle,
                             headers={"Content-Type": "video/mp4"}, timeout=300)
            return {"platform": "tiktok", "status": "uploaded", "id": data.get("publish_id"),
                    "privacy": privacy}
        except Exception as exc:
            logger.error("TikTok upload erreur: %s", exc)
            return {"platform": "tiktok", "status": "failed", "error": str(exc)}

    def _facebook_upload(self, video_path, title, description, token: str = "",
                         page_id: str = "") -> Dict[str, Any]:
        token = token or env("FACEBOOK_PAGE_ACCESS_TOKEN", "")
        page_id = page_id or env("FACEBOOK_PAGE_ID", "")
        if not token or not page_id:
            logger.info("Facebook token absent — publication simulée")
            return {"platform": "facebook", "status": "simulated", "id": "sim_fb_001"}
        try:
            import requests
            url = f"https://graph.facebook.com/v19.0/{page_id}/videos"
            with open(video_path, "rb") as handle:
                response = requests.post(
                    url, data={"description": f"{title}\n{description}", "access_token": token},
                    files={"source": handle}, timeout=300)
            if response.status_code != 200:
                return {"platform": "facebook", "status": "failed", "error": response.text[:300]}
            return {"platform": "facebook", "status": "uploaded", "id": response.json().get("id")}
        except Exception as exc:
            logger.error("Facebook upload erreur: %s", exc)
            return {"platform": "facebook", "status": "failed", "error": str(exc)}

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        editor = payload.get("editor", {}) or {}
        video_path = editor.get("video_path", "")
        seo = (payload.get("seo", {}) or {}).get("seo", {}) or {}
        title = seo.get("title", "AutoStudio Short")
        description = seo.get("description", "")
        tags = [h.lstrip("#") for h in seo.get("hashtags", [])]
        compliance = payload.get("compliance", {}) or {}
        if compliance.get("ai_label_added"):
            description += "\n\n" + compliance.get("ai_label_text", "Contenu généré par IA")

        account = payload.get("account", {}) or {}
        connections = account.get("connections", {}) or {}
        platforms = payload.get("platforms") or list(connections) or ["youtube"]
        settings = payload.get("settings") or {}
        manual = str(settings.get("manual_validation", "false")).strip().lower() in ("1", "true", "yes", "on")
        if manual:
            logger.info("Validation manuelle activée — publication automatique ignorée")
            results = [{"platform": platform, "status": "pending_validation"}
                       for platform in platforms]
            return {"results": results, "self_only": True, "notified": False,
                    "manual_validation": True}

        results = []
        for platform in platforms:
            conn = connections.get(platform) or {}
            self_only = bool(conn.get("self_only", account.get("self_only", True)))
            if platform == "youtube":
                results.append(self._youtube_upload(
                    video_path, title, description, tags,
                    "private" if self_only else "public",
                    access_token=conn.get("token", ""),
                    refresh_token=conn.get("refresh_token", "")))
            elif platform == "tiktok":
                results.append(self._tiktok_upload(
                    video_path, title, "SELF_ONLY" if self_only else "PUBLIC_TO_EVERYONE",
                    token=conn.get("token", "")))
            elif platform == "facebook":
                results.append(self._facebook_upload(
                    video_path, title, description, token=conn.get("token", ""),
                    page_id=conn.get("page_id", "") or conn.get("handle", "")))

        if self_only:
            logger.info("Mode SELF_ONLY : contenus envoyés en privé/brouillon.")
        return {"results": results, "self_only": self_only, "notified": self_only}

    def validate(self, result):
        if not result.get("results"):
            return False, "aucun résultat de publication"
        if any(r.get("status") == "failed" for r in result["results"]):
            return False, "échec publication"
        return True, "publication ok"
