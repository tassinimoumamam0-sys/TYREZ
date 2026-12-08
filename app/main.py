"""AutoStudio — application web complète."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import List
from urllib.parse import quote

from fastapi import FastAPI, Form, Request, Cookie, UploadFile, File
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.auth import (authenticate, create_session, create_user, destroy_session,
                      get_user_from_token)
from app.config import base_url, clamp_duration, data_dir, get
from app.db import models
from app.db.database import get_session, init_db
from app.pipeline.queue import submit
from app.pipeline.tasks import start_scheduler, stop_scheduler
from app.secrets import encrypt

from pathlib import Path as _P
_logdir = _P("logs"); _logdir.mkdir(exist_ok=True)
logging.basicConfig(
    level=get("app.log_level", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.StreamHandler(),
              logging.FileHandler(str(_logdir / "app.log"), encoding="utf-8")],
)
logger = logging.getLogger(__name__)

app = FastAPI(title="AutoStudio")

@app.exception_handler(Exception)
async def _global_exc(request, exc):
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    if request.url.path.startswith("/api/"):
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
    return HTMLResponse(f"<h1>Erreur interne</h1><pre>{exc}</pre>", status_code=500)
BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE / "dashboard" / "templates"))
static_dir = BASE / "dashboard" / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
Path("output").mkdir(exist_ok=True)


def current_user(request: Request):
    token = request.cookies.get("session")
    return get_user_from_token(token)


def login_required(request: Request):
    u = current_user(request)
    if not u:
        return None
    return u


def owned_project(db, pid: int, user):
    """Projet appartenant strictement à l'utilisateur connecté."""
    return db.query(models.Project).filter(
        models.Project.id == pid, models.Project.user_id == user.id).first()


def owned_video(db, vid: int, user):
    """Vidéo appartenant à un projet de l'utilisateur connecté."""
    return db.query(models.Video).join(
        models.Project, models.Project.id == models.Video.project_id).filter(
        models.Video.id == vid, models.Project.user_id == user.id).first()


@app.on_event("startup")
def startup():
    init_db()
    try:
        start_scheduler()
    except Exception as e:
        logger.warning("Scheduler non démarré: %s", e)


@app.on_event("shutdown")
def shutdown():
    stop_scheduler()


# ---------- Auth ----------
@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {})


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    u = authenticate(username, password)
    if not u:
        return templates.TemplateResponse(request, "login.html", {"error": "Identifiants invalides"})
    token = create_session(u.id)
    resp = RedirectResponse(url="/", status_code=303)
    resp.set_cookie("session", token, httponly=True, max_age=7 * 86400)
    return resp


@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return templates.TemplateResponse(request, "register.html", {})


@app.post("/register")
def register(request: Request, username: str = Form(...), email: str = Form(...),
            password: str = Form(...)):
    try:
        u = create_user(username, email, password)
    except ValueError as e:
        return templates.TemplateResponse(request, "register.html", {"error": str(e)})
    token = create_session(u.id)
    resp = RedirectResponse(url="/", status_code=303)
    resp.set_cookie("session", token, httponly=True, max_age=7 * 86400)
    return resp


@app.get("/logout")
def logout(request: Request):
    token = request.cookies.get("session")
    if token:
        destroy_session(token)
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie("session")
    return resp


# ---------- Dashboard ----------
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    projects = db.query(models.Project).filter(models.Project.user_id == u.id).all()
    db.close()
    return templates.TemplateResponse(request, "index.html", {"user": u, "projects": projects})


# ---------- Nouveau projet ----------
@app.get("/projects/new", response_class=HTMLResponse)
def new_project_page(request: Request):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    return templates.TemplateResponse(request, "new_project.html", {"user": u})


@app.post("/projects/new")
def new_project(request: Request, name: str = Form(...), mode: str = Form("influencer"),
                niche: str = Form(""), brand_name: str = Form(""),
                tone: str = Form(""), colors: str = Form(""), products: str = Form(""),
                audience: str = Form(""), avatar_name: str = Form("Mascotte"),
                video_duration: str = Form("60"),
                continuous_generation: str = Form("false")):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    mode = "drama" if mode == "drama" else "influencer"
    db = get_session()
    p = models.Project(user_id=u.id, name=name, mode=mode, niche=niche,
                       brand_name=brand_name, tone=tone,
                       colors=[c.strip() for c in colors.split(",") if c.strip()],
                       products=[x.strip() for x in products.split(",") if x.strip()],
                       audience=audience, avatar_name=avatar_name or "Mascotte")
    db.add(p)
    db.commit()
    db.refresh(p)
    pid = p.id
    defaults = {"video_duration": str(clamp_duration(video_duration)),
                "continuous_generation": continuous_generation,
                "videos_per_day": "0", "language": "fr", "platforms": "youtube,tiktok"}
    for key, value in defaults.items():
        db.add(models.Setting(project_id=pid, key=key, value=value))
    db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{pid}", status_code=303)


@app.get("/projects/{pid}", response_class=HTMLResponse)
def project_page(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    p = db.query(models.Project).filter(models.Project.id == pid,
                                       models.Project.user_id == u.id).first()
    if not p:
        db.close()
        return RedirectResponse(url="/", status_code=303)
    videos = db.query(models.Video).filter(models.Video.project_id == pid).order_by(
        models.Video.created_at.desc()).all()
    trends = db.query(models.Trend).filter(models.Trend.project_id == pid).order_by(
        models.Trend.created_at.desc()).limit(20).all()
    connections = db.query(models.Connection).filter(models.Connection.project_id == pid).all()
    avatar = db.query(models.AvatarProfile).filter(models.AvatarProfile.project_id == pid).first()
    settings = {s.key: s.value for s in db.query(models.Setting).filter(
        models.Setting.project_id == pid).all()}
    characters = db.query(models.Character).filter(
        models.Character.project_id == pid).order_by(models.Character.id).all()
    life_events = db.query(models.LifeEvent).filter(
        models.LifeEvent.project_id == pid).order_by(models.LifeEvent.sequence).all()
    db.close()
    return templates.TemplateResponse(request, "project.html", {
        "user": u, "project": p, "videos": videos, "trends": trends,
        "connections": connections, "avatar": avatar, "settings": settings,
        "characters": characters, "life_events": life_events})


@app.get("/auth/youtube/start")
def youtube_oauth_start(request: Request, project_id: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    client_id = os.getenv("YOUTUBE_CLIENT_ID", "")
    redirect_uri = f"{base_url()}/auth/youtube/callback"
    scope = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
    url = ("https://accounts.google.com/o/oauth2/auth?"
           f"client_id={quote(client_id, safe='')}&redirect_uri={quote(redirect_uri, safe='')}"
           f"&response_type=code&scope={quote(scope, safe='')}"
           f"&access_type=offline&prompt=consent&state={project_id}")
    return RedirectResponse(url=url, status_code=303)


@app.get("/auth/youtube/callback")
def youtube_oauth_callback(request: Request, code: str = None, state: str = None,
                          error: str = None):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    if error or not code:
        return RedirectResponse(url=f"/projects/{state}/connections?err={error}", status_code=303)
    import httpx
    client_id = os.getenv("YOUTUBE_CLIENT_ID", "")
    client_secret = os.getenv("YOUTUBE_CLIENT_SECRET", "")
    redirect_uri = f"{base_url()}/auth/youtube/callback"
    try:
        r = httpx.post("https://oauth2.googleapis.com/token", data={
            "code": code, "client_id": client_id, "client_secret": client_secret,
            "redirect_uri": redirect_uri, "grant_type": "authorization_code"}, timeout=30)
        data = r.json()
    except Exception as e:
        logger.error("YT oauth exchange: %s", e)
        data = {}
    access_token = data.get("access_token", "")
    refresh_token = data.get("refresh_token", "")
    db = get_session()
    pid = int(state) if state else None
    if pid:
        if not db.query(models.Project).filter(models.Project.id == pid,
                                              models.Project.user_id == u.id).first():
            db.close()
            return RedirectResponse(url="/", status_code=303)
        c = db.query(models.Connection).filter(models.Connection.project_id == pid,
                                              models.Connection.platform == "youtube").first()
        if not c:
            c = models.Connection(project_id=pid, platform="youtube")
            db.add(c)
        if access_token:
            c.oauth_token = encrypt(access_token)
        if refresh_token:
            c.refresh_token = encrypt(refresh_token)
        c.handle = "youtube"
        db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{state}/connections", status_code=303)


@app.get("/auth/tiktok/start")
def tiktok_oauth_start(request: Request, project_id: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    client_key = os.getenv("TIKTOK_CLIENT_KEY", "")
    redirect_uri = f"{base_url()}/auth/tiktok/callback"
    scope = "user.info.basic,video.publish,video.upload"
    url = ("https://www.tiktok.com/v2/auth/authorize/?"
           f"client_key={quote(client_key, safe='')}&scope={quote(scope, safe='')}"
           f"&response_type=code&redirect_uri={quote(redirect_uri, safe='')}"
           f"&state={project_id}")
    return RedirectResponse(url=url, status_code=303)


@app.get("/auth/tiktok/callback")
def tiktok_oauth_callback(request: Request, code: str = None, state: str = None,
                         error: str = None):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    if error or not code:
        return RedirectResponse(url=f"/projects/{state}/connections", status_code=303)
    import httpx
    client_key = os.getenv("TIKTOK_CLIENT_KEY", "")
    client_secret = os.getenv("TIKTOK_CLIENT_SECRET", "")
    redirect_uri = f"{base_url()}/auth/tiktok/callback"
    try:
        r = httpx.post("https://open.tiktokapis.com/v2/oauth/token/", data={
            "client_key": client_key, "client_secret": client_secret,
            "code": code, "grant_type": "authorization_code",
            "redirect_uri": redirect_uri}, timeout=30)
        data = r.json()
    except Exception as e:
        logger.error("TikTok oauth: %s", e)
        data = {}
    access_token = data.get("access_token", "")
    db = get_session()
    pid = int(state) if state else None
    if pid:
        if not db.query(models.Project).filter(models.Project.id == pid,
                                              models.Project.user_id == u.id).first():
            db.close()
            return RedirectResponse(url="/", status_code=303)
        c = db.query(models.Connection).filter(models.Connection.project_id == pid,
                                              models.Connection.platform == "tiktok").first()
        if not c:
            c = models.Connection(project_id=pid, platform="tiktok")
            db.add(c)
        if access_token:
            c.oauth_token = encrypt(access_token)
        c.handle = "tiktok"
        db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{state}/connections", status_code=303)

@app.get("/projects/{pid}/connections", response_class=HTMLResponse)
def connections_page(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    p = owned_project(db, pid, u)
    if not p:
        db.close()
        return RedirectResponse(url="/", status_code=303)
    connections = db.query(models.Connection).filter(models.Connection.project_id == pid).all()
    db.close()
    return templates.TemplateResponse(request, "connections.html", {"user": u, "project": p,
                                                                  "connections": connections})


@app.post("/projects/{pid}/connections")
def save_connection(request: Request, pid: int, platform: str = Form(...),
                    handle: str = Form(""), oauth_token: str = Form(""),
                    refresh_token: str = Form(""), self_only: str = Form("true")):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    if not owned_project(db, pid, u):
        db.close()
        return RedirectResponse(url="/", status_code=303)
    c = db.query(models.Connection).filter(models.Connection.project_id == pid,
                                          models.Connection.platform == platform).first()
    if not c:
        c = models.Connection(project_id=pid, platform=platform)
        db.add(c)
    c.handle = handle
    if oauth_token:
        c.oauth_token = encrypt(oauth_token)
    if refresh_token:
        c.refresh_token = encrypt(refresh_token)
    c.self_only = (self_only == "true")
    db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{pid}/connections", status_code=303)


# ---------- Tendances ----------
@app.get("/projects/{pid}/trends", response_class=HTMLResponse)
def trends_page(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    p = owned_project(db, pid, u)
    if not p:
        db.close()
        return RedirectResponse(url="/", status_code=303)
    trends = db.query(models.Trend).filter(models.Trend.project_id == pid).order_by(
        models.Trend.created_at.desc()).all()
    db.close()
    return templates.TemplateResponse(request, "trends.html", {"user": u, "project": p,
                                                             "trends": trends})


@app.post("/api/projects/{pid}/trends/refresh")
def refresh_trends(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return JSONResponse({"error": "auth"}, status_code=401)
    db = get_session()
    p = db.query(models.Project).filter(models.Project.id == pid,
                                       models.Project.user_id == u.id).first()
    if not p:
        db.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    niche = p.niche or p.brand_name or "tech"
    db.close()
    # Reuse trend scout agent
    from app.agents.trend_scout import TrendScout
    ctx = {"client": {"name": p.brand_name or p.name, "niche": niche, "tone": p.tone,
                      "audience": p.audience, "colors": p.colors or []}, "client_id": None}
    agent = TrendScout(ctx)
    res = agent.run({"client": ctx["client"], "niche": niche})
    db = get_session()
    for t in res.get("topics", []):
        db.add(models.Trend(project_id=pid, topic=t.get("topic", ""),
                            source="mixed", score=float(t.get("score", 0)),
                            format_hint=t.get("format", ""), hook_hint=t.get("hook", "")))
    db.commit()
    db.close()
    return JSONResponse({"ok": True, "count": len(res.get("topics", []))})


# ---------- Avatar ----------
@app.get("/projects/{pid}/avatar", response_class=HTMLResponse)
def avatar_page(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    p = owned_project(db, pid, u)
    if not p:
        db.close()
        return RedirectResponse(url="/", status_code=303)
    avatar = db.query(models.AvatarProfile).filter(models.AvatarProfile.project_id == pid).first()
    db.close()
    return templates.TemplateResponse(request, "avatar.html", {"user": u, "project": p,
                                                             "avatar": avatar})


@app.post("/api/projects/{pid}/avatar/generate")
def generate_avatar(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return JSONResponse({"error": "auth"}, status_code=401)
    db = get_session()
    p = db.query(models.Project).filter(models.Project.id == pid,
                                       models.Project.user_id == u.id).first()
    if not p:
        db.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    client = {"name": p.brand_name or p.name, "niche": p.niche, "tone": p.tone,
              "audience": p.audience, "colors": p.colors or [], "avatar_name": p.avatar_name,
              "products": p.products or []}
    from app.agents.art_director import ArtDirector
    agent = ArtDirector({"client": client, "project_id": pid})
    res = agent.run({"client": client, "client_id": pid, "project_id": pid})
    # persist
    av = db.query(models.AvatarProfile).filter(models.AvatarProfile.project_id == pid).first()
    if not av:
        av = models.AvatarProfile(project_id=pid)
        db.add(av)
    av.name = res.get("avatar_name", p.avatar_name)
    av.reference_image = res.get("reference_image", "")
    av.persona = res.get("persona", "")
    db.commit()
    db.close()
    return JSONResponse({"ok": True, "avatar": res})


# ---------- Personnages ----------
CHARACTER_VOICES = ["fr-FR-DeniseNeural", "fr-FR-HenriNeural", "fr-FR-EloiseNeural",
                    "fr-FR-RemyMultilingualNeural"]


@app.get("/projects/{pid}/characters", response_class=HTMLResponse)
def characters_page(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    p = owned_project(db, pid, u)
    if not p:
        db.close()
        return RedirectResponse(url="/", status_code=303)
    characters = db.query(models.Character).filter(
        models.Character.project_id == pid).order_by(models.Character.id).all()
    db.close()
    return templates.TemplateResponse(request, "characters.html", {
        "user": u, "project": p, "characters": characters, "voices": CHARACTER_VOICES})


@app.post("/projects/{pid}/characters")
def add_character(request: Request, pid: int, name: str = Form(...), role: str = Form(""),
                  personality: str = Form(""), appearance: str = Form(""),
                  voice_id: str = Form(""), is_lead: str = Form("")):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    if not owned_project(db, pid, u):
        db.close()
        return RedirectResponse(url="/", status_code=303)
    count = db.query(models.Character).filter(models.Character.project_id == pid).count()
    db.add(models.Character(project_id=pid, name=name.strip()[:120], role=role.strip()[:120],
                            personality=personality, appearance=appearance,
                            voice_id=voice_id or CHARACTER_VOICES[count % len(CHARACTER_VOICES)],
                            is_lead=is_lead == "true"))
    db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{pid}/characters", status_code=303)


@app.post("/api/characters/{cid}/delete")
def delete_character(request: Request, cid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    character = db.query(models.Character).filter(models.Character.id == cid).first()
    if not character or not owned_project(db, character.project_id, u):
        db.close()
        return RedirectResponse(url="/", status_code=303)
    pid = character.project_id
    db.delete(character)
    db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{pid}/characters", status_code=303)


# ---------- Vie construite (influenceur) ----------
@app.get("/projects/{pid}/life", response_class=HTMLResponse)
def life_page(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    p = owned_project(db, pid, u)
    if not p:
        db.close()
        return RedirectResponse(url="/", status_code=303)
    events = db.query(models.LifeEvent).filter(
        models.LifeEvent.project_id == pid).order_by(
        models.LifeEvent.sequence, models.LifeEvent.id).all()
    db.close()
    return templates.TemplateResponse(request, "life.html", {
        "user": u, "project": p, "events": events})


@app.post("/projects/{pid}/life")
def add_life_event(request: Request, pid: int, kind: str = Form("event"),
                   title: str = Form(...), description: str = Form(""),
                   place: str = Form("")):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    if not owned_project(db, pid, u):
        db.close()
        return RedirectResponse(url="/", status_code=303)
    sequence = db.query(models.LifeEvent).filter(
        models.LifeEvent.project_id == pid).count()
    db.add(models.LifeEvent(project_id=pid, kind=kind, title=title.strip()[:200],
                            description=description, place=place.strip()[:200],
                            sequence=sequence))
    db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{pid}/life", status_code=303)


@app.post("/api/life/{eid}/delete")
def delete_life_event(request: Request, eid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    event = db.query(models.LifeEvent).filter(models.LifeEvent.id == eid).first()
    if not event or not owned_project(db, event.project_id, u):
        db.close()
        return RedirectResponse(url="/", status_code=303)
    pid = event.project_id
    db.delete(event)
    db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{pid}/life", status_code=303)


# ---------- Calendrier ----------
@app.get("/projects/{pid}/calendar", response_class=HTMLResponse)
def calendar_page(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    p = owned_project(db, pid, u)
    if not p:
        db.close()
        return RedirectResponse(url="/", status_code=303)
    videos = db.query(models.Video).filter(models.Video.project_id == pid).order_by(
        models.Video.created_at.desc()).all()
    db.close()
    return templates.TemplateResponse(request, "calendar.html", {"user": u, "project": p,
                                                               "videos": videos})


@app.post("/api/videos/{vid}/validate")
def validate_video(request: Request, vid: int, action: str = Form("approve")):
    u = current_user(request)
    if not u:
        return JSONResponse({"error": "auth"}, status_code=401)
    db = get_session()
    v = owned_video(db, vid, u)
    if not v:
        db.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    if action == "approve":
        v.status = "ready"
    else:
        v.status = "rejected"
    db.commit()
    db.close()
    return JSONResponse({"ok": True, "status": v.status})


# ---------- Statistiques ----------
@app.get("/projects/{pid}/stats", response_class=HTMLResponse)
def stats_page(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    p = owned_project(db, pid, u)
    if not p:
        db.close()
        return RedirectResponse(url="/", status_code=303)
    videos = db.query(models.Video).filter(models.Video.project_id == pid).all()
    db.close()
    return templates.TemplateResponse(request, "stats.html", {"user": u, "project": p,
                                                            "videos": videos})


# ---------- Paramètres ----------
@app.get("/projects/{pid}/settings", response_class=HTMLResponse)
def settings_page(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    p = db.query(models.Project).filter(models.Project.id == pid,
                                       models.Project.user_id == u.id).first()
    settings = {s.key: s.value for s in db.query(models.Setting).filter(
        models.Setting.project_id == pid).all()}
    db.close()
    return templates.TemplateResponse(request, "settings.html", {"user": u, "project": p,
                                                               "settings": settings})


@app.post("/projects/{pid}/settings")
def save_settings(request: Request, pid: int, videos_per_day: str = Form("0"),
                  schedule_hours: str = Form("9,11,14,17,20"), language: str = Form("fr"),
                  manual_validation: str = Form("false"), video_duration: str = Form("60"),
                  continuous_generation: str = Form("false"), auto_schedule: str = Form("false"),
                  platforms: List[str] = Form([])):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    db = get_session()
    if not owned_project(db, pid, u):
        db.close()
        return RedirectResponse(url="/", status_code=303)
    count = (videos_per_day or "0").strip() or "0"
    pairs = {"videos_per_day": count, "schedule_hours": schedule_hours,
             "language": language, "manual_validation": manual_validation,
             "video_duration": str(clamp_duration(video_duration)),
             "continuous_generation": continuous_generation,
             "auto_schedule": auto_schedule,
             "platforms": ",".join(platforms)}
    for k, v in pairs.items():
        s = db.query(models.Setting).filter(models.Setting.project_id == pid,
                                           models.Setting.key == k).first()
        if not s:
            s = models.Setting(project_id=pid, key=k)
            db.add(s)
        s.value = v
    db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{pid}/settings", status_code=303)


# ---------- Automation ----------
@app.post("/api/projects/{pid}/run")
def run_automation(request: Request, pid: int):
    u = current_user(request)
    if not u:
        return JSONResponse({"error": "auth"}, status_code=401)
    db = get_session()
    p = db.query(models.Project).filter(models.Project.id == pid,
                                       models.Project.user_id == u.id).first()
    if not p:
        db.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    db.close()
    try:
        task_id = submit(pid, kind="generation")
    except Exception as e:
        logger.exception("File d'attente indisponible")
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
    return JSONResponse({"ok": True, "task_id": task_id, "status": "queued"},
                        status_code=202)


@app.get("/api/tasks/{tid}")
def task_status(request: Request, tid: int):
    u = current_user(request)
    if not u:
        return JSONResponse({"error": "auth"}, status_code=401)
    db = get_session()
    task = db.query(models.Task).filter(models.Task.id == tid).first()
    if not task or (task.project_id and not owned_project(db, task.project_id, u)):
        db.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    data = {"ok": True, "id": task.id, "kind": task.kind, "status": task.status,
            "error": task.error or "", "result": task.result or {}}
    db.close()
    return JSONResponse(data)


@app.post("/api/projects/{pid}/pause")
def pause_automation(request: Request, pid: int):
    return JSONResponse({"ok": True, "paused": True})


@app.get("/auth/facebook/start")
def facebook_oauth_start(request: Request, project_id: int):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    app_id = os.getenv("FACEBOOK_APP_ID", "")
    redirect_uri = f"{base_url()}/auth/facebook/callback"
    scope = "pages_show_list,pages_read_engagement,pages_manage_posts"
    url = ("https://www.facebook.com/v19.0/dialog/oauth?"
           f"client_id={quote(app_id, safe='')}&redirect_uri={quote(redirect_uri, safe='')}"
           f"&scope={quote(scope, safe='')}&state={project_id}")
    return RedirectResponse(url=url, status_code=303)


@app.get("/auth/facebook/callback")
def facebook_oauth_callback(request: Request, code: str = None, state: str = None,
                           error: str = None):
    u = current_user(request)
    if not u:
        return RedirectResponse(url="/login", status_code=303)
    if error or not code:
        return RedirectResponse(url=f"/projects/{state}/connections", status_code=303)
    import httpx
    app_id = os.getenv("FACEBOOK_APP_ID", "")
    app_secret = os.getenv("FACEBOOK_APP_SECRET", "")
    redirect_uri = f"{base_url()}/auth/facebook/callback"
    try:
        r = httpx.get("https://graph.facebook.com/v19.0/oauth/access_token",
                      params={"client_id": app_id, "client_secret": app_secret,
                              "redirect_uri": redirect_uri, "code": code}, timeout=30)
        token = r.json().get("access_token", "")
    except Exception as e:
        logger.error("Facebook oauth: %s", e)
        token = ""
    db = get_session()
    pid = int(state) if state else None
    if pid:
        if not db.query(models.Project).filter(models.Project.id == pid,
                                              models.Project.user_id == u.id).first():
            db.close()
            return RedirectResponse(url="/", status_code=303)
        c = db.query(models.Connection).filter(models.Connection.project_id == pid,
                                              models.Connection.platform == "facebook").first()
        if not c:
            c = models.Connection(project_id=pid, platform="facebook")
            db.add(c)
        if token:
            c.oauth_token = encrypt(token)
        c.handle = "facebook"
        db.commit()
    db.close()
    return RedirectResponse(url=f"/projects/{state}/connections", status_code=303)


@app.get("/api/videos/{vid}/file")
def video_file(request: Request, vid: int):
    u = current_user(request)
    if not u:
        return JSONResponse({"error": "auth"}, status_code=401)
    db = get_session()
    v = db.query(models.Video).filter(models.Video.id == vid).first()
    if not v:
        db.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    p = db.query(models.Project).filter(models.Project.id == v.project_id,
                                       models.Project.user_id == u.id).first()
    if not p:
        db.close()
        return JSONResponse({"error": "forbidden"}, status_code=403)
    path = v.video_path
    db.close()
    if not path or not os.path.exists(path):
        return JSONResponse({"error": "file missing"}, status_code=404)
    return FileResponse(path, media_type="video/mp4")


@app.get("/api/videos/{vid}/thumbnail")
def video_thumb(request: Request, vid: int):
    u = current_user(request)
    if not u:
        return JSONResponse({"error": "auth"}, status_code=401)
    db = get_session()
    v = db.query(models.Video).filter(models.Video.id == vid).first()
    if not v:
        db.close()
        return JSONResponse({"error": "not found"}, status_code=404)
    p = db.query(models.Project).filter(models.Project.id == v.project_id,
                                       models.Project.user_id == u.id).first()
    if not p:
        db.close()
        return JSONResponse({"error": "forbidden"}, status_code=403)
    path = v.thumbnail_path
    db.close()
    if not path or not os.path.exists(path):
        return JSONResponse({"error": "file missing"}, status_code=404)
    return FileResponse(path, media_type="image/jpeg")


@app.get("/health")
def health():
    return {"status": "ok", "app": "AutoStudio"}


@app.get("/legal/privacy", response_class=HTMLResponse)
def privacy(request: Request):
    content = (BASE / "legal" / "privacy.md").read_text(encoding="utf-8")
    return templates.TemplateResponse(request, "legal.html", {"title": "Confidentialité",
                                                            "content": content})


@app.get("/legal/terms", response_class=HTMLResponse)
def terms(request: Request):
    content = (BASE / "legal" / "terms.md").read_text(encoding="utf-8")
    return templates.TemplateResponse(request, "legal.html", {"title": "Conditions",
                                                            "content": content})
