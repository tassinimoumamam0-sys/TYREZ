"""Agent Conformité : droits, anti-tromperie, mention IA, anti-usurpation."""
from __future__ import annotations

import json
import logging
from typing import Any, Dict

from app.agents.base import Agent
from app.config import get

logger = logging.getLogger(__name__)

FORBIDDEN = ["usurpation", "deepfake personne réelle", "tromperie"]


class Compliance(Agent):
    name = "compliance"

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        script = payload.get("scriptwriter", {}).get("script", {})
        seo = payload.get("seo", {}).get("seo", {})
        client = payload.get("client", {})
        text = (script.get("full_text", "") + " " + seo.get("title", "") + " " +
                seo.get("description", "")).lower()
        issues = []
        # usurpation de personne réelle
        if any(w in text for w in ["elon musk", "taylor swift", "mrbeast"]):
            issues.append("mention de personne réelle sans autorisation")
        # tromperie
        if "gagné" in text and "argent facile" in text:
            issues.append("contenu potentiellement trompeur")
        add_ai_label = get("agents.compliance.add_ai_label", True)
        passed = len(issues) == 0
        return {"passed": passed, "issues": issues, "ai_label_added": add_ai_label,
                "ai_label_text": "Contenu généré par IA" if add_ai_label else ""}

    def validate(self, result):
        if not result.get("passed"):
            return False, "; ".join(result.get("issues", [])) or "non conforme"
        return True, "conforme"
