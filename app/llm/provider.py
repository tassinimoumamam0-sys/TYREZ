"""Interface abstraite LLMProvider compatible OpenAI."""
from __future__ import annotations

import json
import logging
import os
import time
from abc import ABC
from typing import Any, Dict, List, Optional

from openai import OpenAI

logger = logging.getLogger(__name__)


class LLMProvider(ABC):
    name: str = "base"
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    timeout: int = 30
    priority: int = 99

    def __init__(self, name, base_url, api_key="", model="", timeout=30, priority=99):
        self.name = name
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.priority = priority
        self._client: Optional[OpenAI] = None

    def client(self) -> OpenAI:
        if self._client is None:
            self._client = OpenAI(
                base_url=self.base_url,
                api_key=self.api_key or "not-needed",
                timeout=self.timeout,
                max_retries=0,
            )
        return self._client

    def is_available(self) -> bool:
        if self.name == "local":
            return True
        return bool(self.api_key and self.api_key not in ("", "not-needed"))

    def chat(self, messages: List[Dict[str, str]], temperature: float = 0.7,
             max_tokens: int = 1024, **kwargs) -> str:
        resp = self.client().chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )
        return resp.choices[0].message.content or ""

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "base_url": self.base_url, "model": self.model,
                "priority": self.priority}
