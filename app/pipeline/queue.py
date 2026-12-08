"""File d'attente locale des générations (aucun service externe).

Les demandes sont exécutées une par une par un worker dédié : l'utilisateur peut
lancer autant de générations qu'il veut, elles sont mises en file et jamais
perdues par une réponse HTTP trop longue.
"""
from __future__ import annotations

import logging
import queue
import threading

from app.db import models
from app.db.database import get_session

logger = logging.getLogger(__name__)

_queue: "queue.Queue[tuple]" = queue.Queue()
_worker: threading.Thread | None = None
_lock = threading.Lock()


def _loop() -> None:
    while True:
        task_id, project_id = _queue.get()
        try:
            from app.pipeline.runner import run_project
            run_project(project_id, task_id=task_id)
        except Exception:
            logger.exception("Génération du projet %s échouée (tâche %s)", project_id, task_id)
        finally:
            _queue.task_done()


def _ensure_worker() -> None:
    global _worker
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_loop, name="autostudio-queue", daemon=True)
            _worker.start()


def enqueue(task_id: int, project_id: int) -> None:
    _ensure_worker()
    _queue.put((task_id, project_id))


def submit(project_id: int, kind: str = "generation") -> int:
    """Crée une tâche persistée puis l'ajoute à la file. Retourne son id."""
    db = get_session()
    try:
        task = models.Task(project_id=project_id, kind=kind, status="queued")
        db.add(task)
        db.commit()
        db.refresh(task)
        task_id = task.id
    finally:
        db.close()
    enqueue(task_id, project_id)
    return task_id
