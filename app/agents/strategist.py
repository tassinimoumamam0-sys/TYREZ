"""Agent stratège : calendrier éditorial piloté par les réglages du projet."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List

from app.agents.base import Agent

logger = logging.getLogger(__name__)


def _split_csv(value) -> List[str]:
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def _hours(value) -> List[int]:
    out = []
    for part in _split_csv(value):
        try:
            hour = int(part)
        except ValueError:
            continue
        if 0 <= hour <= 23:
            out.append(hour)
    return out


def _per_day(value) -> int:
    """0 (ou vide) signifie « illimité » côté application."""
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


class Strategist(Agent):
    name = "strategist"

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        trends = payload.get("trend_scout", {}) or {}
        topics = trends.get("topics", []) or []
        client = payload.get("client", {}) or {}
        settings = payload.get("settings", {}) or {}

        platforms = (payload.get("platforms") or _split_csv(settings.get("platforms"))
                     or ["youtube", "tiktok"])
        hours = _hours(settings.get("schedule_hours")) or [9, 11, 14, 17, 20]
        per_day = _per_day(settings.get("videos_per_day"))
        cadence_label = "illimitée" if per_day == 0 else f"{per_day} / jour"

        prompt = (
            f"Client: {client.get('name','')} niche={client.get('niche','')} "
            f"ton={client.get('tone','')}\n"
            f"Sujets candidats: {topics}\n"
            f"Plateformes: {platforms}\n"
            "Produis un calendrier éditorial JSON: liste d'entrées "
            '[{"platform":..., "topic":..., "series":..., "hook_variant": "A|B", '
            '"scheduled_hour": int, "format": "short|story|tutorial"}]. '
            "Pas de doublons de sujet consécutifs. Diversité de formats."
        )
        raw = ""
        try:
            raw = self.llm("Tu es un stratège de contenu court. Réponds uniquement en JSON valide.",
                           prompt)
        except Exception as exc:
            logger.warning("LLM stratège indisponible: %s", exc)
        entries: List[Dict[str, Any]] = []
        try:
            start, end = raw.find("["), raw.rfind("]") + 1
            entries = json.loads(raw[start:end]) if start >= 0 else []
        except Exception as exc:
            logger.warning("Calendrier LLM illisible: %s", exc)

        if not entries:
            entries = self._fallback(platforms, topics, client, hours, per_day)
        for index, entry in enumerate(entries):
            entry.setdefault("scheduled_hour", hours[index % len(hours)])
        return {"entries": entries, "per_day": per_day, "platforms": platforms,
                "cadence": cadence_label}

    @staticmethod
    def _fallback(platforms: List[str], topics: List[Dict[str, Any]], client: Dict[str, Any],
                  hours: List[int], per_day: int) -> List[Dict[str, Any]]:
        count = max(len(platforms), per_day if per_day > 0 else len(platforms))
        entries = []
        for index in range(count):
            platform = platforms[index % len(platforms)]
            topic = (topics[index % len(topics)].get("topic") if topics
                     else client.get("niche") or "contenu")
            entries.append({
                "platform": platform, "topic": topic, "series": "Série A",
                "hook_variant": "A" if index % 2 == 0 else "B",
                "scheduled_hour": hours[index % len(hours)], "format": "short",
            })
        return entries

    def validate(self, result):
        if not result.get("entries"):
            return False, "calendrier vide"
        return True, f"{len(result['entries'])} entrées"
