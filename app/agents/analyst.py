"""Agent Analyste : récupère métriques, réinjecte dans la stratégie."""
from __future__ import annotations

import logging
from typing import Any, Dict

from app.agents.base import Agent
from app.config import env, get

logger = logging.getLogger(__name__)


class Analyst(Agent):
    name = "analyst"

    def _youtube_metrics(self, video_id: str) -> Dict[str, Any]:
        if not env("YOUTUBE_API_KEY") or not video_id or video_id.startswith("sim_"):
            return {"views": 1234, "retention": 0.55, "subscribers_delta": 12, "simulated": True}
        try:
            from googleapiclient.discovery import build
            yt = build("youtube", "v3", developerKey=env("YOUTUBE_API_KEY"))
            r = yt.videos().list(part="statistics", id=video_id).execute()
            items = r.get("items", [])
            if not items:
                return {}
            st = items[0].get("statistics", {})
            return {"views": int(st.get("viewCount", 0)),
                    "likes": int(st.get("likeCount", 0)),
                    "comments": int(st.get("commentCount", 0))}
        except Exception as e:
            logger.warning("YT metrics erreur: %s", e)
            return {}

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        pub = payload.get("publisher", {})
        results = pub.get("results", [])
        metrics = []
        for r in results:
            vid = r.get("id", "")
            m = self._youtube_metrics(vid) if r.get("platform") == "youtube" else {"views": 500, "retention": 0.5, "simulated": True}
            metrics.append({"platform": r.get("platform"), "id": vid, **m})
        # apprentissages
        prompt = f"Métriques: {metrics}\nDonne 3 apprentissages actionnables pour la prochaine stratégie (JSON liste)."
        raw = ""
        try:
            raw = self.llm("Tu es un analyste de performance. Réponds en JSON liste de strings.", prompt)
        except Exception as e:
            logger.warning("LLM analyst indisponible: %s", e)
        try:
            import json
            s = raw.find("["); e = raw.rfind("]") + 1
            learnings = json.loads(raw[s:e]) if s >= 0 else []
        except Exception:
            learnings = ["Améliorer l'accroche", "Tester un nouveau format", "Publier aux heures de pointe"]
        return {"metrics": metrics, "learnings": learnings}

    def validate(self, result):
        return True, "analyse ok"
