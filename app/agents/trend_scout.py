"""Agent veille tendances (YouTube Data API + pytrends)."""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from app.agents.base import Agent
from app.config import env, get

logger = logging.getLogger(__name__)


class TrendScout(Agent):
    name = "trend_scout"

    def _youtube_popular(self, niche: str) -> List[Dict[str, Any]]:
        key = env("YOUTUBE_API_KEY")
        if not key:
            logger.info("Pas de YOUTUBE_API_KEY — tendances simulées")
            return [{"title": f"Tendance simulée: {niche} #1",
                     "views": 100000, "format": "short", "hook": f"Tu ne savais pas ça sur {niche}"}]
        try:
            from googleapiclient.discovery import build
            yt = build("youtube", "v3", developerKey=key)
            q = niche or "shorts"
            res = yt.search().list(q=q, part="snippet", type="video",
                                   order="viewCount", maxResults=get("agents.trend_scout.youtube_max_results", 25),
                                   videoDuration="short").execute()
            out = []
            for it in res.get("items", []):
                out.append({"title": it["snippet"]["title"],
                            "channel": it["snippet"]["channelTitle"],
                            "format": "short",
                            "hook": it["snippet"]["title"][:60]})
            return out
        except Exception as e:
            logger.warning("YouTube API erreur: %s", e)
            return []

    def _pytrends(self, niche: str) -> List[str]:
        try:
            from pytrends.request import TrendReq
            pt = TrendReq(hl="fr-FR", tz=60)
            kw = niche.split()[:1] or ["shorts"]
            pt.build_payload(kw, timeframe="now 7-d")
            df = pt.related_queries()
            out = []
            for k, v in (df or {}).items():
                if isinstance(v, dict) and v.get("top") is not None:
                    out += list(v["top"]["query"].head(5))
            return out
        except Exception as e:
            logger.warning("pytrends erreur: %s", e)
            return []

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        niche = payload.get("niche") or payload.get("client", {}).get("niche", "")
        yt = self._youtube_popular(niche)
        pt = self._pytrends(niche)
        # classement par LLM
        prompt = (
            f"Niche: {niche}\nVidéos populaires: {yt[:10]}\nRequêtes tendance: {pt[:15]}\n"
            "Classe 5 sujets par potentiel viral (titre court + hook). "
            "Réponds en JSON: [{\"topic\":..., \"score\":0-100, \"format\":..., \"hook\":...}]"
        )
        topics = []
        try:
            raw = self.llm("Tu es un analyste de tendances YouTube/TikTok. Réponds uniquement en JSON valide.",
                           prompt)
            import json
            start = raw.find("[")
            end = raw.rfind("]") + 1
            topics = json.loads(raw[start:end]) if start >= 0 else []
        except Exception as e:
            logger.warning("LLM tendances indisponible: %s", e)
            topics = [{"topic": f"Découverte {niche}", "score": 75, "format": "short",
                       "hook": f"Tu ne savais pas ça sur {niche}"},
                      {"topic": f"Astuces {niche}", "score": 70, "format": "tutorial",
                       "hook": f"3 astuces {niche} en 30s"}]
        return {"niche": niche, "youtube": yt, "pytrends": pt, "topics": topics}

    def validate(self, result):
        if not result.get("topics"):
            return False, "aucun sujet trouvé"
        return True, f"{len(result['topics'])} sujets"
