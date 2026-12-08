"""Planification des générations automatiques (APScheduler, 0 €).

Aucun plafond global : seuls les projets dont le réglage `auto_schedule` est
activé sont planifiés, aux heures définies par le projet.
"""
from __future__ import annotations

import logging
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import get
from app.db import models
from app.db.database import get_session

logger = logging.getLogger(__name__)

_scheduler = None


def start_scheduler():
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    _scheduler = BackgroundScheduler()
    hours = get("cadence.schedule_hours", [9, 11, 14, 17, 20])
    for hour in hours:
        _scheduler.add_job(run_scheduled_batch, "cron", hour=hour, minute=0,
                           id=f"batch_{hour}")
    _scheduler.start()
    logger.info("Scheduler démarré: %s", hours)
    return _scheduler


def stop_scheduler():
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def run_scheduled_batch():
    """Met en file une génération pour chaque projet en planification automatique."""
    logger.info("Batch planifié %s", datetime.utcnow().isoformat())
    db = get_session()
    try:
        rows = db.query(models.Setting).filter(
            models.Setting.key == "auto_schedule",
            models.Setting.value.in_(["true", "1", "yes", "on"])).all()
        project_ids = [row.project_id for row in rows]
    except Exception as exc:
        logger.error("Lecture des projets planifiés impossible: %s", exc)
        project_ids = []
    finally:
        db.close()

    from app.pipeline.queue import submit
    for project_id in project_ids:
        try:
            submit(project_id, kind="scheduled")
        except Exception as exc:
            logger.error("Planification du projet %s impossible: %s", project_id, exc)
