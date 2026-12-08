"""Routeur LLM multi-fournisseurs avec bascule automatique."""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Optional

from openai import APIError, APIStatusError, APITimeoutError, RateLimitError

from app.config import get, env
from app.llm.cache import LLMCache
from app.llm.provider import LLMProvider

logger = logging.getLogger(__name__)


class QuotaCounter:
    """Compteur simple de requêtes par fournisseur (par jour)."""
    def __init__(self):
        self._counts: Dict[str, int] = {}
        self._day: str = time.strftime("%Y-%m-%d")

    def _reset_if_new_day(self):
        today = time.strftime("%Y-%m-%d")
        if today != self._day:
            self._counts.clear()
            self._day = today

    def inc(self, name: str):
        self._reset_if_new_day()
        self._counts[name] = self._counts.get(name, 0) + 1

    def get(self, name: str) -> int:
        self._reset_if_new_day()
        return self._counts.get(name, 0)


def build_providers() -> List[LLMProvider]:
    cfg = get("llm", {})
    providers_cfg = cfg.get("providers", [])
    out = []
    for pc in providers_cfg:
        name = pc["name"]
        api_key = pc.get("api_key", "") or ""
        if pc.get("api_key_env"):
            api_key = env(pc["api_key_env"], "") or ""
        # fournisseur local : pas de clé requise
        if name == "local" and not api_key:
            api_key = "not-needed"
        # openrouter free_only : on garde le modèle tel quel
        p = LLMProvider(
            name=name,
            base_url=pc["base_url"],
            api_key=api_key,
            model=pc["model"],
            timeout=pc.get("timeout", 30),
            priority=pc.get("priority", 99),
        )
        out.append(p)
    out.sort(key=lambda x: x.priority)
    return out


class LLMRouter:
    def __init__(self):
        self.providers = build_providers()
        self.cache = LLMCache(
            path=get("llm.cache.path", "./data/llm_cache.db"),
            ttl=get("llm.cache.ttl_seconds", 86400),
        )
        self.cache_enabled = get("llm.cache.enabled", True)
        self.max_retries = get("llm.max_retries_per_provider", 2)
        self.backoff = get("llm.backoff_seconds", 2)
        self.quota = QuotaCounter()

    def _available(self, p: LLMProvider) -> bool:
        if p.name == "local":
            import socket, threading
            result = {"ok": False}
            def _check():
                try:
                    s = socket.create_connection(("127.0.0.1", 1234), timeout=0.5)
                    s.close()
                    result["ok"] = True
                except Exception:
                    result["ok"] = False
            t = threading.Thread(target=_check, daemon=True)
            t.start()
            t.join(timeout=1.0)
            return result["ok"]
        return bool(p.api_key and p.api_key not in ("", "not-needed"))

    def chat(self, messages, temperature=0.7, max_tokens=1024, use_cache=True, **kwargs) -> str:
        cache_key = self.cache.make_key(
            # clé globale : on utilise le premier provider potentiellement ; mais cache par messages
            "any", messages, temperature, max_tokens)
        if use_cache and self.cache_enabled:
            cached = self.cache.get(cache_key)
            if cached is not None:
                logger.debug("LLM cache hit")
                return cached

        last_err = None
        for p in self.providers:
            if not self._available(p):
                continue
            for attempt in range(self.max_retries + 1):
                try:
                    out = p.chat(messages, temperature=temperature, max_tokens=max_tokens, **kwargs)
                    self.quota.inc(p.name)
                    if use_cache and self.cache_enabled:
                        self.cache.set(cache_key, out)
                    logger.info("LLM ok via %s (quota=%d)", p.name, self.quota.get(p.name))
                    return out
                except (RateLimitError, APITimeoutError, APIStatusError, APIError) as e:
                    last_err = e
                    status = getattr(e, "status_code", None)
                    logger.warning("LLM %s failed (attempt %d): %s", p.name, attempt, e)
                    if isinstance(e, RateLimitError) or status == 429:
                        break  # passe au fournisseur suivant
                    time.sleep(self.backoff)
                except Exception as e:
                    last_err = e
                    logger.warning("LLM %s unexpected error: %s", p.name, e)
                    break
        raise RuntimeError(f"Tous les fournisseurs LLM ont échoué: {last_err}")


# Singleton
_router: Optional[LLMRouter] = None


def get_router() -> LLMRouter:
    global _router
    if _router is None:
        _router = LLMRouter()
    return _router


def llm_chat(messages, **kwargs) -> str:
    return get_router().chat(messages, **kwargs)
