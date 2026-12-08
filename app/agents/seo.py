"""Agent SEO : titres, descriptions, hashtags, miniatures."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict

from app.agents.base import Agent
from app.config import get

logger = logging.getLogger(__name__)


class SEO(Agent):
    name = "seo"

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        script = payload.get("scriptwriter", {}).get("script", {})
        client = payload.get("client", {})
        title_max = get("agents.seo.title_max_length", 100)
        n_hash = get("agents.seo.hashtag_count", 8)
        prompt = (
            f"Marque: {client.get('name','')} niche={client.get('niche','')}\n"
            f"Script hook: {script.get('hook','')}\nSujet: {script.get('topic','')}\n"
            f"Génère JSON: {{\"title\": \"<= {title_max} chars\", \"description\": \"...\", "
            f"\"hashtags\": [\"#...\"] ({n_hash} items), \"thumbnail_text\": \"court\"}}"
        )
        raw = ""
        try:
            raw = self.llm("Tu es un expert SEO YouTube/TikTok. Réponds uniquement en JSON valide.", prompt)
        except Exception as e:
            logger.warning("LLM seo indisponible: %s", e)
        try:
            s = raw.find("{"); e = raw.rfind("}") + 1
            seo = json.loads(raw[s:e]) if s >= 0 else {}
            if not seo:
                seo = {"title": script.get("hook", "")[:title_max],
                       "description": script.get("full_text", ""),
                       "hashtags": ["#shorts", "#tiktok"], "thumbnail_text": script.get("hook", "")[:40]}
        except Exception:
            seo = {"title": script.get("hook", "")[:title_max],
                   "description": script.get("full_text", ""),
                   "hashtags": ["#shorts", "#tiktok"], "thumbnail_text": script.get("hook", "")[:40]}
        return {"seo": seo}

    def validate(self, result):
        if not result.get("seo", {}).get("title"):
            return False, "pas de titre"
        return True, "seo ok"
