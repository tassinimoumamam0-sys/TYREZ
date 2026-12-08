"""Agent scénariste : drama multi-personnages ou vie d'influenceur.

Garantit un texte suffisamment long pour une vidéo d'au moins 50 secondes,
même sans fournisseur LLM disponible (repli déterministe).
"""
from __future__ import annotations

import json
import logging
import math
import re
from typing import Any, Dict, List, Optional

from app.agents.base import Agent
from app.config import MIN_VIDEO_SECONDS, clamp_duration

logger = logging.getLogger(__name__)

# Débit moyen d'une voix française (mots/seconde).
WORDS_PER_SECOND = 2.4

_DRAMA_VISUALS = [
    "cinematic rainy street at night", "dramatic close-up portrait",
    "empty corridor with harsh light", "two people facing each other",
    "city skyline at dusk", "tense office confrontation",
    "suspenseful doorway shadow", "sunset rooftop confrontation",
]

_LIFE_VISUALS = [
    "morning routine in a bright kitchen", "person walking through the city",
    "workspace desk with notebook", "cafe meeting with friends",
    "evening skyline from a window", "product close-up on a table",
    "gym routine early morning", "cozy living room at night",
]

_DRAMA_LINES = [
    "{a} : Personne ne savait vraiment ce que cachait {topic}.",
    "{b} : Tu es sûr de vouloir remuer tout ça maintenant ?",
    "{a} : J'ai vu quelque chose hier soir, et ça change tout.",
    "{b} : Arrête, si on continue, on ne pourra plus revenir en arrière.",
    "{a} : Il y a un détail que tout le monde a ignoré depuis le début.",
    "Narrateur : La tension montait, et le silence devenait insupportable.",
    "{b} : Alors dis-moi la vérité, même si elle fait mal.",
    "{a} : Ce n'était pas un accident, quelqu'un avait tout prévu.",
    "Narrateur : Au même moment, un message inattendu a tout bouleversé.",
    "{b} : Je ne peux pas y croire, {product} n'était qu'un prétexte.",
    "{a} : Tu avais raison depuis le départ, et je ne t'ai pas écouté.",
    "Narrateur : Le rebondissement allait révéler la vraie nature de {topic}.",
    "{b} : Si on s'en sort, rien ne sera plus jamais comme avant.",
    "{a} : Il reste une chose à faire, et elle va tout changer.",
    "Narrateur : Et c'est là que tout a basculé, en quelques secondes.",
    "{b} : Regarde bien, parce que la suite va te surprendre.",
    "{a} : La vérité sur {topic} est enfin sortie au grand jour.",
    "Narrateur : À toi de juger, maintenant que tu connais toute l'histoire.",
]

_LIFE_LINES = [
    "Voix off : Nouvelle journée pour {name}, et rien ne se passe comme prévu.",
    "{name} : Ce matin, je me réveille dans {place}, avec une idée fixe en tête.",
    "{name} : Ma routine commence toujours par un peu de silence et de café.",
    "Voix off : {name} garde le même rituel depuis des semaines, et ça marche.",
    "{name} : Aujourd'hui, je dois avancer sur {topic} sans perdre le rythme.",
    "{name} : J'ai testé {product} dans mon quotidien, et le résultat m'a surpris.",
    "Voix off : Entre deux rendez-vous, {name} note tout dans son carnet.",
    "{name} : Le soir, je repense à cette journée et à ce que j'ai appris.",
    "{name} : Ce n'est pas parfait, mais chaque petit pas compte vraiment.",
    "Voix off : {name} prépare déjà la suite, avec une nouvelle idée en tête.",
    "{name} : Si tu veux suivre cette vie de près, reste jusqu'au bout.",
    "{name} : On se retrouve très vite pour le prochain épisode de cette histoire.",
    "{name} : Aujourd'hui, {place} ressemble exactement à ce que j'imaginais.",
    "{name} : Je garde {product} à portée de main, parce que ça fait partie du rituel.",
]


def _word_count(text: str) -> int:
    return len((text or "").split())


def _split_speaker(line: str) -> tuple:
    """Sépare « Nom : réplique » en (nom, réplique)."""
    match = re.match(r"^([^:]{1,40})\s*:\s*(.+)$", (line or "").strip())
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return "", (line or "").strip()


def _context(payload: Dict[str, Any]) -> Dict[str, str]:
    client = payload.get("client") or {}
    characters = [c for c in (payload.get("characters") or []) if isinstance(c, dict)]
    events = [e for e in (payload.get("life_events") or []) if isinstance(e, dict)]
    lead = next((c.get("name") for c in characters if c.get("is_lead") and c.get("name")), None)
    names = [c.get("name") for c in characters if c.get("name")]
    protagonist = lead or (names[0] if names else "") or client.get("avatar_name") or "Alex"
    antagonist = next((n for n in names if n != protagonist), None) or "Sam"
    topic = (payload.get("strategist", {}).get("entries") or [{}])[0].get("topic")
    if not topic:
        topics = payload.get("trend_scout", {}).get("topics") or []
        topic = topics[0].get("topic") if topics else ""
    topic = topic or client.get("niche") or client.get("brand_name") or "leur secret"
    products = client.get("products") or []
    product = products[0] if products else (client.get("brand_name") or "leur projet")
    place = next((e.get("place") for e in reversed(events) if e.get("place")),
                 client.get("niche") or "la ville")
    return {
        "name": protagonist, "a": protagonist, "b": antagonist,
        "topic": str(topic), "product": str(product), "place": str(place),
        "brand": client.get("brand_name") or client.get("name") or "",
        "tone": client.get("tone") or "dramatique",
    }


def _fill(template: str, ctx: Dict[str, str]) -> str:
    try:
        return template.format(**ctx)
    except (KeyError, IndexError):
        return template


class Scriptwriter(Agent):
    name = "scriptwriter"

    # ---------- génération déterministe (fonctionne hors ligne) ----------

    def _scenes_from_pool(self, pool: List[str], ctx: Dict[str, str], duration: int,
                          min_words: int, visuals: List[str]) -> List[Dict[str, Any]]:
        count = max(8, min(24, math.ceil(min_words / 14)))
        per_scene = max(1, math.ceil(min_words / count))
        scenes: List[Dict[str, Any]] = []
        cursor = 0
        last = ""
        for index in range(count):
            lines: List[str] = []
            words = 0
            attempts = 0
            while words < per_scene and attempts < 8:
                line = _fill(pool[cursor % len(pool)], ctx)
                cursor += 1
                attempts += 1
                if line == last:
                    continue
                lines.append(line)
                words += _word_count(_split_speaker(line)[1])
                last = line
            if not lines:
                lines = [_fill(pool[index % len(pool)], ctx)]
            speakers = [_split_speaker(line)[0] for line in lines]
            speaker = next((s for s in speakers if s), "")
            text = " ".join(_split_speaker(line)[1] for line in lines)
            scenes.append({
                "speaker": speaker,
                "text": text,
                "visual": visuals[index % len(visuals)],
                "duration": round(duration / count, 2),
            })
        return scenes

    def _deterministic(self, payload: Dict[str, Any], mode: str, duration: int,
                       min_words: int) -> Dict[str, Any]:
        ctx = _context(payload)
        if mode == "drama":
            scenes = self._scenes_from_pool(list(_DRAMA_LINES), ctx, duration, min_words,
                                            _DRAMA_VISUALS)
            structure = {
                "hook": scenes[0]["text"],
                "tension": scenes[min(2, len(scenes) - 1)]["text"],
                "twist": scenes[len(scenes) // 2]["text"],
                "ending": scenes[-1]["text"],
            }
            hook = scenes[0]["text"]
        else:
            scenes = self._scenes_from_pool(list(_LIFE_LINES), ctx, duration, min_words,
                                            _LIFE_VISUALS)
            structure = {
                "identity": f"{ctx['name']} — {ctx['topic']}",
                "routine": scenes[1]["text"] if len(scenes) > 1 else scenes[0]["text"],
                "event": scenes[len(scenes) // 2]["text"],
                "product": ctx["product"],
                "cta": scenes[-1]["text"],
            }
            hook = scenes[0]["text"]
        return {
            "hook": hook,
            "body": " ".join(s["text"] for s in scenes[1:-1]) or hook,
            "retention_loop": "Et ce n'est pas tout...",
            "cta": scenes[-1]["text"],
            "structure": structure,
            "scenes": scenes,
            "duration_sec": duration,
        }

    # ---------- tentative LLM (locale d'abord, gratuite) ----------

    def _llm_script(self, payload: Dict[str, Any], mode: str, duration: int,
                    min_words: int) -> Optional[Dict[str, Any]]:
        settings = payload.get("settings") or {}
        if str(settings.get("use_llm", "true")).lower() in ("false", "0", "no", "off"):
            return None
        client = payload.get("client") or {}
        characters = payload.get("characters") or []
        events = payload.get("life_events") or []
        ctx = _context(payload)
        names = ", ".join(c.get("name", "") for c in characters if isinstance(c, dict)) or "Narrateur"
        if mode == "drama":
            brief = ("Structure dramatique obligatoire : accroche, tension croissante, "
                     "rebondissement, chute. Alterne les répliques entre les personnages.")
        else:
            brief = ("Continue la vie du personnage : routine, lieu, événement en cours, "
                     "intégration naturelle du produit ou de la marque, puis appel à l'action.")
        prompt = (
            f"Projet: {client.get('name','')} | niche={client.get('niche','')} | "
            f"ton={client.get('tone','')} | audience={client.get('audience','')} | "
            f"produits={client.get('products', [])} | personnages={names}\n"
            f"Événements de vie récents: {[e.get('title') for e in events][-3:]}\n"
            f"Sujet: {ctx['topic']}\nDurée cible: {duration} s minimum {MIN_VIDEO_SECONDS} s.\n"
            f"{brief}\n"
            "Réponds uniquement en JSON valide :\n"
            '{"structure": {"hook": "...", "tension": "...", "twist": "...", "ending": "..."}, '
            '"scenes": [{"speaker": "Nom ou Narrateur", "text": "réplique", '
            '"visual": "mots-clés visuels en anglais"}]}\n'
            f"Écris au moins {min_words} mots au total, en 8 à 16 scènes."
        )
        try:
            raw = self.llm("Tu es un scénariste de vidéos verticales. Réponds uniquement en JSON valide.",
                           prompt)
        except Exception as exc:
            logger.info("LLM scénariste indisponible (%s) — repli local", exc)
            return None
        try:
            start, end = raw.find("{"), raw.rfind("}") + 1
            data = json.loads(raw[start:end]) if start >= 0 else {}
        except Exception:
            return None
        scenes = []
        for item in (data.get("scenes") or [])[:16]:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or item.get("line") or "").strip()
            if not text:
                continue
            scenes.append({
                "speaker": str(item.get("speaker") or "").strip(),
                "text": text,
                "visual": str(item.get("visual") or "").strip() or "cinematic scene",
                "duration": round(duration / max(len(data.get("scenes") or []), 1), 2),
            })
        if len(scenes) < 8 or sum(_word_count(s["text"]) for s in scenes) < min_words * 0.9:
            logger.info("Script LLM trop court (%d scènes) — repli local", len(scenes))
            return None
        return {"structure": data.get("structure") or {}, "scenes": scenes}

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        client = payload.get("client") or {}
        settings = payload.get("settings") or {}
        mode = (payload.get("mode") or client.get("mode") or "influencer").lower()
        if mode in ("creator", "brand"):
            mode = "influencer"
        if mode != "drama":
            mode = "influencer"
        duration = clamp_duration(
            payload.get("duration_seconds") or client.get("video_duration")
            or settings.get("video_duration") or 60
        )
        min_words = max(120, int(duration * WORDS_PER_SECOND * 1.12))

        script = self._deterministic(payload, mode, duration, min_words)
        improved = self._llm_script(payload, mode, duration, min_words)
        if improved:
            script["scenes"] = improved["scenes"]
            script["structure"] = improved["structure"] or script["structure"]
            script["hook"] = script["structure"].get("hook") or script["hook"]
            script["body"] = " ".join(s["text"] for s in script["scenes"][1:-1])
            script["cta"] = script["scenes"][-1]["text"]

        full_text = " ".join(s["text"] for s in script["scenes"]).strip()
        script.update({
            "full_text": full_text,
            "topic": _context(payload)["topic"],
            "mode": mode,
            "duration_sec": duration,
            "word_count": _word_count(full_text),
            "min_words": min_words,
            "entry": (payload.get("strategist", {}).get("entries") or [{}])[0],
        })
        return {"script": script}

    def validate(self, result):
        script = result.get("script", {})
        if not script.get("hook") or not script.get("full_text"):
            return False, "script incomplet"
        if len(script.get("hook", "")) > 200:
            return False, "accroche trop longue"
        if script.get("word_count", 0) < 110:
            return False, "script trop court pour 50 secondes"
        if len(script.get("scenes") or []) < 8:
            return False, "moins de 8 scènes"
        return True, "script ok"
