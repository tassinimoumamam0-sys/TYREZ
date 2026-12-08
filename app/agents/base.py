"""Classe de base pour les agents AutoStudio."""
from __future__ import annotations

import logging
from typing import Any, Dict

from app.llm.router import llm_chat

logger = logging.getLogger(__name__)


class Agent:
    name: str = "base"

    def __init__(self, client_ctx: Dict[str, Any] = None):
        self.ctx = client_ctx or {}

    def llm(self, system: str, user: str, **kw) -> str:
        msgs = [{"role": "system", "content": system},
                {"role": "user", "content": user}]
        return llm_chat(msgs, **kw)

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    def validate(self, result: Dict[str, Any]) -> (bool, str):
        """Retourne (ok, raison). Surchargeable."""
        return True, "ok"
