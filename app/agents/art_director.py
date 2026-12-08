"""Agent directeur artistique & avatar (profil persistant)."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict

from app.agents.base import Agent
from app.config import data_dir, get

logger = logging.getLogger(__name__)


class ArtDirector(Agent):
    name = "art_director"

    def _avatar_dir(self, client_id):
        d = data_dir() / "avatars" / str(client_id or "default")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _generate_reference_image(self, prompt: str, out_path: Path) -> bool:
        # Tentative Stable Diffusion local (diffusers) — optionnel
        try:
            import torch
            from diffusers import StableDiffusionPipeline
            model = get("agents.avatar.sd_model", "runwayml/stable-diffusion-v1-5")
            pipe = StableDiffusionPipeline.from_pretrained(model)
            if torch.cuda.is_available():
                pipe = pipe.to("cuda")
            img = pipe(prompt, num_inference_steps=20).images[0]
            img.save(out_path)
            return True
        except Exception as e:
            logger.info("SD local indisponible (%s) — avatar placeholder", e)
        # Fallback: placeholder Pillow
        try:
            from PIL import Image, ImageDraw, ImageFont
            img = Image.new("RGB", (512, 512), (30, 30, 60))
            d = ImageDraw.Draw(img)
            d.text((40, 230), "AVATAR", fill=(255, 120, 60))
            img.save(out_path)
            return True
        except Exception as e:
            logger.warning("Pillow indisponible: %s", e)
            return False

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        client = payload.get("client", {})
        client_id = payload.get("client_id")
        name = client.get("avatar_name", "Mascotte")
        tone = client.get("tone", "")
        colors = client.get("colors", [])
        prompt = (f"Avatar mascotte pour la marque {client.get('name','')}, "
                  f"ton {tone}, couleurs {colors}, style cohérent, fond neutre, "
                  f"personnage amical, haute qualité")
        out_path = self._avatar_dir(client_id) / "reference.png"
        ok = self._generate_reference_image(prompt, out_path)
        persona_prompt = (
            f"Marque: {client.get('name','')} ton={tone} audience={client.get('audience','')} "
            f"produits={client.get('products',[])}\n"
            "Rédige une fiche personnage persistante (nom, personnalité, style visuel, "
            "voix, phrases récurrentes) en 8-10 lignes."
        )
        try:
            persona = self.llm("Tu es un directeur artistique. Crée une fiche de personnage cohérente.",
                               persona_prompt)
        except Exception as e:
            logger.warning("LLM persona indisponible: %s", e)
            persona = f"Mascotte {name} — ton {tone}, avatar cohérent pour {client.get('name','')}"
        return {
            "avatar_name": name,
            "reference_image": str(out_path) if ok else "",
            "persona": persona,
            "prompt": prompt,
        }

    def validate(self, result):
        if not result.get("persona"):
            return False, "pas de fiche personnage"
        return True, "avatar ok"
