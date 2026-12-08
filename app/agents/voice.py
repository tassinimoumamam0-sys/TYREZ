"""Agent Voix : edge-tts, une voix par personnage, segments horodatés (0 €)."""
from __future__ import annotations

import asyncio
import logging
import subprocess
from pathlib import Path
from typing import Any, Dict, List

from app.agents.base import Agent
from app.config import data_dir, get

logger = logging.getLogger(__name__)


def _ffmpeg() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _duration(path: Path) -> float:
    try:
        from moviepy import AudioFileClip
        clip = AudioFileClip(str(path))
        value = float(clip.duration or 0)
        clip.close()
        return value
    except Exception as exc:
        logger.debug("durée audio illisible (%s): %s", path, exc)
        return 0.0


class Voice(Agent):
    name = "voice"

    def _out_dir(self, project_id) -> Path:
        directory = data_dir() / "audio" / str(project_id or "default")
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    @staticmethod
    async def _save(text: str, voice: str, path: Path) -> None:
        import edge_tts
        await edge_tts.Communicate(text, voice).save(str(path))

    def _synthesize(self, text: str, voice: str, path: Path) -> bool:
        text = (text or "").strip()
        if not text:
            return False
        try:
            asyncio.run(self._save(text, voice, path))
            return path.exists() and path.stat().st_size > 500
        except Exception as exc:
            logger.warning("edge-tts erreur (%s): %s", voice, exc)
            return False

    def _concat(self, paths: List[Path], out_path: Path) -> None:
        if len(paths) == 1:
            out_path.write_bytes(paths[0].read_bytes())
            return
        listing = out_path.with_suffix(".txt")
        listing.write_text("\n".join(f"file '{p.as_posix()}'" for p in paths), encoding="utf-8")
        try:
            subprocess.run([_ffmpeg(), "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                            "-c", "copy", str(out_path)],
                           check=True, capture_output=True)
            if out_path.exists() and out_path.stat().st_size > 500:
                return
        except Exception as exc:
            logger.info("concat ffmpeg indisponible, repli moviepy: %s", exc)
        from moviepy import AudioFileClip, concatenate_audioclips
        clips = [AudioFileClip(str(p)) for p in paths]
        joined = concatenate_audioclips(clips)
        joined.write_audiofile(str(out_path), logger=None)
        for clip in clips:
            clip.close()
        joined.close()

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        script = payload.get("scriptwriter", {}).get("script", {})
        scenes = [s for s in (script.get("scenes") or []) if s.get("text")]
        project_id = payload.get("project_id") or payload.get("client_id")
        out_dir = self._out_dir(project_id)

        default_voice = get("agents.voice.voice_id", "fr-FR-DeniseNeural")
        avatar = payload.get("art_director") or {}
        if avatar.get("voice_id"):
            default_voice = avatar["voice_id"]
        voices = {c.get("name"): c.get("voice_id") for c in (payload.get("characters") or [])
                  if isinstance(c, dict) and c.get("name") and c.get("voice_id")}

        segments: List[Dict[str, Any]] = []
        paths: List[Path] = []
        cursor = 0.0
        failed = 0
        if scenes:
            for index, scene in enumerate(scenes):
                voice_id = voices.get(scene.get("speaker")) or default_voice
                line_path = out_dir / f"line_{index:02d}.mp3"
                if not self._synthesize(scene["text"], voice_id, line_path):
                    failed += 1
                    continue
                seconds = _duration(line_path)
                if seconds <= 0:
                    failed += 1
                    continue
                segments.append({"index": index, "start": round(cursor, 3), "end": round(cursor + seconds, 3),
                                 "text": scene["text"], "speaker": scene.get("speaker", "")})
                cursor += seconds
                paths.append(line_path)

        if not paths:
            text = script.get("full_text", "")
            whole = out_dir / "voice.mp3"
            if self._synthesize(text, default_voice, whole):
                seconds = _duration(whole)
                return {"audio_path": str(whole), "segments": [
                            {"index": 0, "start": 0.0, "end": round(seconds, 3), "text": text, "speaker": ""}],
                        "duration": round(seconds, 2), "voice_id": default_voice,
                        "ok": True, "text": text, "failed_lines": 0}
            return {"audio_path": "", "segments": [], "duration": 0.0,
                    "voice_id": default_voice, "ok": False, "text": text}

        audio_path = out_dir / "voice.mp3"
        try:
            self._concat(paths, audio_path)
        except Exception as exc:
            logger.warning("assemblage audio échoué: %s", exc)
            audio_path = paths[0]
        return {"audio_path": str(audio_path), "segments": segments,
                "duration": round(cursor, 2), "voice_id": default_voice, "ok": True,
                "text": script.get("full_text", ""), "failed_lines": failed}

    def validate(self, result):
        if not result.get("ok") or not result.get("audio_path"):
            return False, "synthèse vocale échouée"
        if float(result.get("duration") or 0) <= 0:
            return False, "audio vide"
        return True, "voix ok"
