"""Le Réalisateur orchestre et valide chaque étape (max 2 itérations)."""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List

from app.agents.base import Agent
from app.config import get

logger = logging.getLogger(__name__)

MAX_ITERS = get("director.max_iterations", 2)


class Director(Agent):
    name = "director"

    def __init__(self, client_ctx=None):
        super().__init__(client_ctx)
        self.steps: List[Dict[str, Any]] = []

    def register(self, name: str, agent: Agent, validate: Callable = None):
        self.steps.append({"name": name, "agent": agent, "validate": validate or agent.validate})

    def run_pipeline(self, initial: Dict[str, Any]) -> Dict[str, Any]:
        state = dict(initial)
        for step in self.steps:
            name = step["name"]
            agent = step["agent"]
            validate = step["validate"]
            logger.info("=== Étape: %s ===", name)
            ok = False
            last_err = ""
            for it in range(1, MAX_ITERS + 1):
                try:
                    result = agent.run(state)
                except Exception as e:
                    last_err = str(e)
                    logger.error("Agent %s erreur: %s", name, e)
                    result = {"error": str(e)}
                state[name] = result
                passed, reason = validate(result)
                if passed:
                    ok = True
                    logger.info("Étape %s validée (iter %d): %s", name, it, reason)
                    break
                last_err = reason
                logger.warning("Étape %s refusée (iter %d): %s", name, it, reason)
                # feedback pour la prochaine itération
                state["_feedback"] = reason
            if not ok:
                raise RuntimeError(f"Étape '{name}' non validée après {MAX_ITERS} itérations: {last_err}")
        state.pop("_feedback", None)
        return state

    def run(self, payload):
        return self.run_pipeline(payload)
