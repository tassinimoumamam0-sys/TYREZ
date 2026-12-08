"""Authentification locale sans service payant."""
import hashlib
import os
import secrets
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.db import models
from app.db.database import get_session


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200000).hex()


def create_user(username: str, email: str, password: str) -> models.User:
    db = get_session()
    try:
        if db.query(models.User).filter(
                (models.User.username == username) | (models.User.email == email)).first():
            raise ValueError("Utilisateur ou email déjà existant")
        salt = secrets.token_hex(16)
        u = models.User(username=username, email=email,
                        password_hash=_hash_password(password, salt), salt=salt)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u
    finally:
        db.close()


def authenticate(username: str, password: str):
    db = get_session()
    try:
        u = db.query(models.User).filter(models.User.username == username).first()
        if not u:
            return None
        if _hash_password(password, u.salt) != u.password_hash:
            return None
        return u
    finally:
        db.close()


def create_session(user_id: int) -> str:
    db = get_session()
    try:
        token = secrets.token_urlsafe(48)
        s = models.SessionToken(token=token, user_id=user_id,
                                expires_at=datetime.utcnow() + timedelta(days=7))
        db.add(s)
        db.commit()
        return token
    finally:
        db.close()


def get_user_from_token(token: str):
    if not token:
        return None
    db = get_session()
    try:
        s = db.query(models.SessionToken).filter(models.SessionToken.token == token).first()
        if not s or s.expires_at < datetime.utcnow():
            return None
        return db.query(models.User).filter(models.User.id == s.user_id).first()
    finally:
        db.close()


def destroy_session(token: str):
    db = get_session()
    try:
        db.query(models.SessionToken).filter(models.SessionToken.token == token).delete()
        db.commit()
    finally:
        db.close()
