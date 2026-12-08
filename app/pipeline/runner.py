"""Exécution complète d'une génération pour un projet chargé depuis la base."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List

from app.config import clamp_duration
from app.db import models
from app.db.database import get_session
from app.pipeline.orchestrator import run_full_pipeline
from app.secrets import decrypt

logger = logging.getLogger(__name__)

DEFAULT_VOICES = ("fr-FR-DeniseNeural", "fr-FR-HenriNeural")


def resolve_platforms(settings: Dict[str, str],
                      connections: List[models.Connection]) -> List[str]:
    """Plateformes configurées pour le projet (réglages) ou comptes connectés."""
    raw = (settings.get("platforms") or "").strip()
    if raw:
        chosen = [part.strip() for part in raw.split(",") if part.strip()]
    else:
        chosen = [c.platform for c in connections if c.platform]
    return chosen or ["youtube", "tiktok"]


def read_settings(db, project_id: int) -> Dict[str, str]:
    rows = db.query(models.Setting).filter(models.Setting.project_id == project_id).all()
    return {row.key: row.value for row in rows}


def build_profile(project: models.Project, settings: Dict[str, str]) -> Dict[str, Any]:
    return {
        "name": project.brand_name or project.name,
        "project_name": project.name,
        "mode": (project.mode or "influencer").lower(),
        "niche": project.niche or "",
        "brand_name": project.brand_name or "",
        "tone": project.tone or "",
        "colors": project.colors or [],
        "products": project.products or [],
        "audience": project.audience or "",
        "avatar_name": project.avatar_name or "Alex",
        "language": settings.get("language", project.language or "fr"),
        "video_duration": clamp_duration(settings.get("video_duration", 60)),
        "continuous": str(settings.get("continuous_generation", "false")).lower()
        in ("true", "1", "yes", "on"),
    }


def _ensure_characters(db, project: models.Project) -> List[models.Character]:
    characters = db.query(models.Character).filter(
        models.Character.project_id == project.id).order_by(models.Character.id).all()
    mode = (project.mode or "").lower()
    if mode == "drama" and len(characters) < 2:
        specs = [
            (project.avatar_name or "Alex", "protagoniste", "déterminé et loyal",
             "grand, cheveux courts, veste sombre", DEFAULT_VOICES[0], True),
            ("Sam", "antagoniste", "mystérieux et rusé",
             "mince, regard intense, manteau long", DEFAULT_VOICES[1], False),
        ]
        existing = {c.name for c in characters}
        for name, role, personality, appearance, voice, lead in specs:
            if name in existing:
                continue
            db.add(models.Character(project_id=project.id, name=name, role=role,
                                    personality=personality, appearance=appearance,
                                    voice_id=voice, is_lead=lead))
        db.commit()
        characters = db.query(models.Character).filter(
            models.Character.project_id == project.id).order_by(models.Character.id).all()
    elif not characters:
        lead = models.Character(project_id=project.id, name=project.avatar_name or "Alex",
                                role="créateur", personality="authentique et curieux",
                                appearance="style cohérent et reconnaissable",
                                voice_id=DEFAULT_VOICES[0], is_lead=True)
        db.add(lead)
        db.commit()
        db.refresh(lead)
        characters = [lead]
    return characters


def _accounts(connections: List[models.Connection]) -> Dict[str, Any]:
    return {
        "self_only": True,
        "connections": {
            c.platform: {
                "token": decrypt(c.oauth_token or ""),
                "refresh_token": decrypt(c.refresh_token or ""),
                "self_only": bool(c.self_only),
                "handle": c.handle or "",
                "page_id": c.handle or "",
            } for c in connections
        },
    }


def _set_task(task_id, status: str, **fields) -> None:
    if not task_id:
        return
    db = get_session()
    try:
        task = db.query(models.Task).filter(models.Task.id == task_id).first()
        if task:
            task.status = status
            for key, value in fields.items():
                setattr(task, key, value)
            task.updated_at = datetime.utcnow()
            db.commit()
    finally:
        db.close()


def run_project(project_id: int, task_id: int = None) -> Dict[str, Any]:
    """Charge le projet, exécute le pipeline et persiste vidéo, story et tâche."""
    _set_task(task_id, "running")

    db = get_session()
    try:
        project = db.query(models.Project).filter(models.Project.id == project_id).first()
        if not project:
            _set_task(task_id, "failed", error="projet introuvable")
            return {"ok": False, "error": "projet introuvable"}

        settings = read_settings(db, project_id)
        connections = db.query(models.Connection).filter(
            models.Connection.project_id == project_id).all()
        platforms = resolve_platforms(settings, connections)
        characters = _ensure_characters(db, project)
        events = db.query(models.LifeEvent).filter(
            models.LifeEvent.project_id == project_id).order_by(
            models.LifeEvent.sequence, models.LifeEvent.id).all()

        profile = build_profile(project, settings)
        profile["platforms"] = platforms
        account = _accounts(connections)
        characters_data = [{
            "name": c.name, "role": c.role, "personality": c.personality,
            "appearance": c.appearance, "voice_id": c.voice_id,
            "is_lead": bool(c.is_lead),
        } for c in characters]
        life_data = [{
            "kind": e.kind, "title": e.title, "description": e.description,
            "place": e.place,
        } for e in events]
        duration = clamp_duration(settings.get("video_duration", 60))

        video = models.Video(project_id=project_id, status="rendering",
                             platform=",".join(platforms)[:20], privacy="private")
        db.add(video)
        db.commit()
        db.refresh(video)
        video_id = video.id
    finally:
        db.close()

    try:
        state = run_full_pipeline(
            project_id=project_id, profile=profile, platforms=platforms,
            account=account, duration_seconds=duration, characters=characters_data,
            life_events=life_data, settings=settings)
    except Exception as exc:
        logger.exception("Pipeline échoué pour le projet %s", project_id)
        db = get_session()
        try:
            failed = db.query(models.Video).filter(models.Video.id == video_id).first()
            if failed:
                failed.status = "failed"
                db.commit()
        finally:
            db.close()
        _set_task(task_id, "failed", error=str(exc)[:2000])
        raise

    editor = state.get("editor", {}) or {}
    seo = (state.get("seo", {}) or {}).get("seo", {}) or {}
    script = (state.get("scriptwriter", {}) or {}).get("script", {}) or {}
    publish = state.get("publisher", {}) or {}

    db = get_session()
    try:
        video = db.query(models.Video).filter(models.Video.id == video_id).first()
        video.title = (seo.get("title") or "")[:200]
        video.script = script.get("full_text", "")
        video.video_path = editor.get("video_path", "")
        video.thumbnail_path = editor.get("thumbnail_path", "")
        video.seo = {**seo, "publish": publish.get("results", [])}
        video.metrics = (state.get("analyst", {}) or {}).get("metrics", {})
        manual = str(settings.get("manual_validation", "false")).strip().lower() in ("1", "true", "yes", "on")
        video.privacy = "private" if publish.get("self_only", True) else "public"
        if editor.get("video_path"):
            video.status = "draft" if manual else "ready"
        else:
            video.status = "failed"
        db.add(models.Story(project_id=project_id, video_id=video_id,
                            mode=profile.get("mode", "influencer"),
                            title=(seo.get("title") or "")[:200],
                            structure=script.get("structure") or {},
                            full_text=script.get("full_text", "")))
        db.commit()
        result = {
            "ok": True, "video_id": video_id, "video_path": video.video_path,
            "thumbnail_path": video.thumbnail_path, "duration_seconds": duration,
            "platforms": platforms, "seo": seo, "publish": publish,
            "scenes": len(script.get("scenes") or []),
            "characters": [c["name"] for c in characters_data],
            "mode": profile.get("mode"),
        }
    finally:
        db.close()

    _set_task(task_id, "done", result=result)
    return result
