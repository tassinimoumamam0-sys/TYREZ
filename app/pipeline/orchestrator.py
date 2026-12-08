"""Orchestrateur : assemble les agents et lance le pipeline pour un projet."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from app.agents.analyst import Analyst
from app.agents.art_director import ArtDirector
from app.agents.compliance import Compliance
from app.agents.director import Director
from app.agents.editor import Editor
from app.agents.publisher import Publisher
from app.agents.scriptwriter import Scriptwriter
from app.agents.seo import SEO
from app.agents.strategist import Strategist
from app.agents.trend_scout import TrendScout
from app.agents.voice import Voice
from app.config import clamp_duration

logger = logging.getLogger(__name__)


def run_full_pipeline(project_id: int, profile: Dict[str, Any],
                      platforms: List[str] = None,
                      account: Dict[str, Any] = None,
                      duration_seconds=None,
                      characters: List[Dict[str, Any]] = None,
                      life_events: List[Dict[str, Any]] = None,
                      settings: Dict[str, Any] = None) -> Dict[str, Any]:
    """Lance le pipeline complet avec les données dynamiques du projet.

    `profile` contient niche, marque, ton, couleurs, produits, audience, avatar…
    `account` contient les connexions sociales réelles (jetons déchiffrés).
    """
    profile = dict(profile or {})
    settings = dict(settings or {})
    platforms = list(platforms or profile.get("platforms") or ["youtube", "tiktok"])
    characters = list(characters or [])
    life_events = list(life_events or [])

    duration = clamp_duration(
        duration_seconds if duration_seconds is not None
        else profile.get("video_duration") or settings.get("video_duration") or 60
    )
    profile["video_duration"] = duration
    profile.setdefault("mode", "influencer")
    profile["platforms"] = platforms
    profile["characters"] = characters
    profile["life_events"] = life_events

    initial = {
        "client_id": project_id,
        "project_id": project_id,
        "client": profile,
        "platforms": platforms,
        "account": account or {},
        "duration_seconds": duration,
        "characters": characters,
        "life_events": life_events,
        "settings": settings,
        "niche": profile.get("niche") or profile.get("brand_name") or "tech",
        "mode": profile.get("mode"),
        "continuous": _as_bool(settings.get("continuous_generation")),
    }

    ctx = {"client_id": project_id, "project_id": project_id, "client": profile,
           "settings": settings, "mode": profile.get("mode")}
    director = Director(ctx)
    director.register("trend_scout", TrendScout(ctx))
    director.register("strategist", Strategist(ctx))
    director.register("scriptwriter", Scriptwriter(ctx))
    director.register("art_director", ArtDirector(ctx))
    director.register("voice", Voice(ctx))
    director.register("editor", Editor(ctx))
    director.register("seo", SEO(ctx))
    director.register("compliance", Compliance(ctx))
    director.register("publisher", Publisher(ctx))
    director.register("analyst", Analyst(ctx))
    return director.run_pipeline(initial)


def _as_bool(value: Optional[Any]) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")
