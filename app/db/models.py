from datetime import datetime, timedelta

from sqlalchemy import (Boolean, Column, DateTime, Float, ForeignKey, Integer,
                        JSON, String, Text)
from sqlalchemy.orm import relationship

from app.db.database import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(80), unique=True, nullable=False)
    email = Column(String(200), unique=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    salt = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    projects = relationship("Project", back_populates="user", cascade="all,delete")
    sessions = relationship("SessionToken", back_populates="user", cascade="all,delete")


class SessionToken(Base):
    __tablename__ = "sessions"
    id = Column(Integer, primary_key=True)
    token = Column(String(128), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    user = relationship("User", back_populates="sessions")


class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    name = Column(String(200), nullable=False)
    mode = Column(String(20), default="creator")  # creator | brand
    niche = Column(String(200), default="")
    brand_name = Column(String(200), default="")
    tone = Column(String(200), default="")
    colors = Column(JSON, default=list)
    products = Column(JSON, default=list)
    audience = Column(String(300), default="")
    avatar_name = Column(String(120), default="Mascotte")
    language = Column(String(10), default="fr")
    created_at = Column(DateTime, default=datetime.utcnow)
    user = relationship("User", back_populates="projects")
    videos = relationship("Video", back_populates="project", cascade="all,delete")
    connections = relationship("Connection", back_populates="project", cascade="all,delete")


class Connection(Base):
    __tablename__ = "connections"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    platform = Column(String(20), nullable=False)  # youtube | tiktok
    handle = Column(String(120), default="")
    oauth_token = Column(Text, default="")
    refresh_token = Column(Text, default="")
    self_only = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    project = relationship("Project", back_populates="connections")


class AvatarProfile(Base):
    __tablename__ = "avatar_profiles"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    name = Column(String(120))
    reference_image = Column(String(500), default="")
    voice_id = Column(String(120), default="")
    persona = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class Trend(Base):
    __tablename__ = "trends"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    topic = Column(String(300))
    source = Column(String(50), default="youtube")
    score = Column(Float, default=0.0)
    format_hint = Column(String(120), default="")
    hook_hint = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class Video(Base):
    __tablename__ = "videos"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    title = Column(String(200), default="")
    script = Column(Text, default="")
    status = Column(String(30), default="draft")  # draft|rendering|ready|published|failed|rejected
    platform = Column(String(20), default="youtube")
    video_path = Column(String(500), default="")
    thumbnail_path = Column(String(500), default="")
    scheduled_at = Column(DateTime, nullable=True)
    published_at = Column(DateTime, nullable=True)
    platform_video_id = Column(String(200), default="")
    privacy = Column(String(20), default="private")
    seo = Column(JSON, default=dict)
    metrics = Column(JSON, default=dict)
    retention = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)
    project = relationship("Project", back_populates="videos")


class Task(Base):
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=True)
    video_id = Column(Integer, ForeignKey("videos.id"), nullable=True)
    kind = Column(String(60))
    status = Column(String(20), default="pending")
    payload = Column(JSON, default=dict)
    result = Column(JSON, default=dict)
    error = Column(Text, default="")
    attempts = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)


class ComplianceCheck(Base):
    __tablename__ = "compliance_checks"
    id = Column(Integer, primary_key=True)
    video_id = Column(Integer, ForeignKey("videos.id"))
    passed = Column(Boolean, default=False)
    issues = Column(JSON, default=list)
    ai_label_added = Column(Boolean, default=False)
    checked_at = Column(DateTime, default=datetime.utcnow)


class Setting(Base):
    __tablename__ = "settings"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    key = Column(String(80), nullable=False)
    value = Column(Text, default="")
    updated_at = Column(DateTime, default=datetime.utcnow)


class Character(Base):
    """Personnage d'un projet (drama multi-personnages ou influenceur persistant)."""
    __tablename__ = "characters"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    name = Column(String(120), nullable=False)
    role = Column(String(120), default="")
    personality = Column(Text, default="")
    appearance = Column(Text, default="")
    voice_id = Column(String(120), default="")
    is_lead = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class LifeEvent(Base):
    """Événement / routine / arc de vie du personnage influenceur."""
    __tablename__ = "life_events"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    character_id = Column(Integer, ForeignKey("characters.id"), nullable=True)
    kind = Column(String(30), default="event")  # routine | event | arc
    title = Column(String(200), default="")
    description = Column(Text, default="")
    place = Column(String(200), default="")
    sequence = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)


class Story(Base):
    """Historique des scénarios générés, pour la continuité narrative."""
    __tablename__ = "stories"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    video_id = Column(Integer, ForeignKey("videos.id"), nullable=True)
    mode = Column(String(20), default="drama")
    title = Column(String(200), default="")
    structure = Column(JSON, default=dict)
    full_text = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
