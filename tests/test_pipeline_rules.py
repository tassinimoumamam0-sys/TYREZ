from app.agents.scriptwriter import Scriptwriter
from app.config import MIN_VIDEO_SECONDS, clamp_duration
from app.db import models
from app.pipeline.runner import resolve_platforms


def _payload(mode="drama"):
    return {
        "client": {"name": "Studio", "niche": "tech", "tone": "dramatique",
                   "products": ["Casque X"], "audience": "18-34 ans",
                   "avatar_name": "Léa", "video_duration": 50},
        "characters": [
            {"name": "Léa", "voice_id": "fr-FR-DeniseNeural", "is_lead": True},
            {"name": "Sam", "voice_id": "fr-FR-HenriNeural", "is_lead": False},
        ],
        "life_events": [{"kind": "event", "title": "Déménagement", "place": "Lyon"}],
        "mode": mode,
        "duration_seconds": 50,
        "settings": {"use_llm": "false"},
        "strategist": {"entries": [{"topic": "le secret du casque"}]},
        "trend_scout": {"topics": []},
    }


def test_minimum_duration_is_fifty_seconds():
    assert MIN_VIDEO_SECONDS == 50
    assert clamp_duration(10) == 50
    assert clamp_duration("49") == 50
    assert clamp_duration("") >= 50
    assert clamp_duration("", default=50) == 50
    assert clamp_duration("120") == 120


def test_drama_script_is_long_enough_and_alternates_speakers():
    result = Scriptwriter({}).run(_payload("drama"))
    script = result["script"]
    assert script["mode"] == "drama"
    assert len(script["scenes"]) >= 8
    assert script["word_count"] >= 110
    assert len({scene["speaker"] for scene in script["scenes"]}) >= 2
    assert script["structure"]["twist"]


def test_influencer_script_uses_life_continuity_and_product():
    result = Scriptwriter({}).run(_payload("influencer"))
    script = result["script"]
    text = script["full_text"].lower()
    assert script["mode"] == "influencer"
    assert len(script["scenes"]) >= 8
    assert script["word_count"] >= 110
    assert "casque x" in text
    assert "lyon" in text


def test_resolve_platforms_prefers_project_settings():
    class Connection:
        platform = "facebook"

    assert resolve_platforms({"platforms": "youtube,tiktok"}, [Connection()]) == [
        "youtube", "tiktok"]
    assert resolve_platforms({}, [Connection()]) == ["facebook"]
    assert resolve_platforms({}, []) == ["youtube", "tiktok"]


def test_dynamic_tables_exist():
    assert models.Character.__tablename__ == "characters"
    assert models.LifeEvent.__tablename__ == "life_events"
    assert models.Story.__tablename__ == "stories"
