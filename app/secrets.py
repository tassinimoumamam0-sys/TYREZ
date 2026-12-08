"""Chiffrement local des jetons OAuth au repos (0 €, aucune clé tierce).

Utilise AUTOSTUDIO_MASTER_KEY s'il est présent. Sans clé, les valeurs restent
en clair : l'application fonctionne, mais il est recommandé de définir la clé.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os

logger = logging.getLogger(__name__)

PREFIX = "enc:"


def _fernet():
    raw = (os.getenv("AUTOSTUDIO_MASTER_KEY", "") or "").strip()
    if not raw:
        return None
    try:
        from cryptography.fernet import Fernet
        key = raw.encode()
        if len(key) != 44:
            key = base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest())
        return Fernet(key)
    except Exception as exc:  # pragma: no cover - dépend de l'environnement
        logger.warning("chiffrement des jetons indisponible: %s", exc)
        return None


def encrypt(value: str) -> str:
    """Chiffre une valeur ; renvoie la valeur d'origine si aucune clé n'est configurée."""
    if not value or value.startswith(PREFIX):
        return value
    f = _fernet()
    if f is None:
        return value
    try:
        return PREFIX + f.encrypt(value.encode("utf-8")).decode()
    except Exception as exc:  # pragma: no cover
        logger.warning("échec du chiffrement: %s", exc)
        return value


def decrypt(value: str) -> str:
    """Déchiffre une valeur ; compatible avec les jetons enregistrés en clair."""
    if not value or not value.startswith(PREFIX):
        return value
    f = _fernet()
    if f is None:
        return ""
    try:
        return f.decrypt(value[len(PREFIX):].encode()).decode("utf-8")
    except Exception:
        return ""
