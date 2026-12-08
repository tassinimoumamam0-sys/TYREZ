"""Agent Visuel & Monteur : FFmpeg natif, 9:16, 50 s minimum, sous-titres et musique."""
from __future__ import annotations

import logging
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

from app.agents.base import Agent
from app.config import clamp_duration, data_dir, get

logger = logging.getLogger(__name__)

_FONT_CANDIDATES = (
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/calibri.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
)
FONT = next((f for f in _FONT_CANDIDATES if Path(f).exists()), _FONT_CANDIDATES[0])


def _ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _fetch_scene_image(seed: str, out_path: Path) -> bool:
    """Récupère une vraie photo 9:16 via Lorem Picsum (sans clé ni compte)."""
    token = urllib.parse.quote(str(seed or "scene").strip().lower()[:48], safe="") or "scene"
    url = f"https://picsum.photos/seed/{token}/1080/1920"
    try:
        with urllib.request.urlopen(
                urllib.request.Request(url, headers={"User-Agent": "AutoStudio/1.0"}),
                timeout=12) as resp:
            data = resp.read()
        if len(data) < 1000:
            return False
        out_path.write_bytes(data)
        from PIL import Image
        with Image.open(out_path) as img:
            img.convert("RGB").save(out_path, "JPEG", quality=90)
        return True
    except Exception as exc:
        logger.debug("photo %r indisponible: %s", seed, exc)
        return False


def _gradient_image(out_path: Path, idx: int, width: int, height: int, title: str = "") -> None:
    """Dégradé vectorisé + formes : image variée, jamais un fond uni."""
    import numpy as np
    from PIL import Image, ImageDraw

    ys = np.arange(height)[:, None] / height
    xs = np.arange(width)[None, :] / width
    base = (idx * 47) % 256
    arr = np.stack([
        (base + xs * 80 + ys * 40).clip(0, 255),
        (60 + xs * 40 + ys * 120).clip(0, 255),
        (120 - xs * 30 + ys * 60).clip(0, 255),
    ], axis=-1).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    for i in range(5):
        x1 = (idx * 137 + i * 211) % (width - 160)
        y1 = (idx * 97 + i * 173) % (height - 160)
        side = 80 + i * 40
        draw.ellipse([x1, y1, x1 + side, y1 + side],
                     outline=(255 - i * 40, 120 + i * 25, 80 + i * 30), width=3)
    if title:
        try:
            from PIL import ImageFont
            draw.text((40, height // 2), title[:40], fill="white",
                      font=ImageFont.truetype(FONT, 48))
        except OSError:
            pass
    img.save(out_path, "JPEG")


def _cover_image(source: Path, out_path: Path, width: int, height: int,
                 caption: str = "") -> bool:
    """Recadre une photo en 9:16 et incruste la réplique (Pillow, une seule fois)."""
    from PIL import Image, ImageDraw, ImageFont

    try:
        with Image.open(source) as original:
            img = original.convert("RGB")
    except Exception as exc:
        logger.debug("image illisible %s: %s", source, exc)
        return False
    scale = max(width / img.width, height / img.height)
    img = img.resize((max(width, int(img.width * scale + 0.5)),
                      max(height, int(img.height * scale + 0.5))), Image.LANCZOS)
    left, top = (img.width - width) // 2, (img.height - height) // 2
    img = img.crop((left, top, left + width, top + height))

    if caption.strip():
        try:
            font = ImageFont.truetype(FONT, 46)
            draw = ImageDraw.Draw(img, "RGBA")
            lines: List[str] = []
            current = ""
            for word in caption.split():
                candidate = f"{current} {word}".strip()
                if draw.textlength(candidate, font=font) <= width - 120:
                    current = candidate
                else:
                    if current:
                        lines.append(current)
                    current = word
            if current:
                lines.append(current)
            lines = lines[-3:]
            line_height = 58
            box_top = height - 120 - (line_height * len(lines) + 28)
            draw.rounded_rectangle([40, box_top, width - 40, height - 90], radius=18,
                                   fill=(0, 0, 0, 170))
            for index, line in enumerate(lines):
                text_width = draw.textlength(line, font=font)
                draw.text(((width - text_width) / 2, box_top + 14 + index * line_height),
                          line, font=font, fill=(255, 255, 255, 255))
        except OSError as exc:
            logger.debug("légende ignorée: %s", exc)
    img.save(out_path, "JPEG", quality=90)
    return True


def _probe_duration(path: str) -> float:
    """Durée audio/vidéo via FFmpeg (aucune dépendance de rendu)."""
    try:
        result = subprocess.run([_ffmpeg_exe(), "-i", path], capture_output=True, text=True)
        match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr or "")
        if not match:
            return 0.0
        hours, minutes, seconds = match.groups()
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except Exception as exc:
        logger.debug("durée illisible (%s): %s", path, exc)
        return 0.0


class Editor(Agent):
    name = "editor"

    def _out_dir(self, project_id) -> Path:
        directory = data_dir() / "videos" / str(project_id or "default")
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def _transcribe(self, audio_path: str) -> List[Dict[str, Any]]:
        """Sous-titres horodatés via faster-whisper (secours optionnel)."""
        if not audio_path:
            return []
        try:
            from faster_whisper import WhisperModel
            wav_path = audio_path
            if not audio_path.lower().endswith(".wav"):
                wav_path = str(Path(audio_path).with_suffix(".wav"))
                subprocess.run([_ffmpeg_exe(), "-y", "-i", audio_path, "-ar", "16000",
                                "-ac", "1", wav_path],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            model = WhisperModel("base", device="cpu", compute_type="int8")
            segments, _ = model.transcribe(wav_path, language="fr", word_timestamps=True)
            captions: List[Dict[str, Any]] = []
            for seg in segments:
                words = list(seg.words or [])
                for start in range(0, len(words), 4):
                    chunk = words[start:start + 4]
                    captions.append({"start": float(chunk[0].start),
                                     "end": float(chunk[-1].end),
                                     "text": " ".join(w.word.strip() for w in chunk)})
                if not words:
                    captions.append({"start": float(seg.start), "end": float(seg.end),
                                     "text": seg.text.strip()})
            return [c for c in captions if c["text"]]
        except Exception as exc:
            logger.warning("sous-titres whisper indisponibles: %s", exc)
            return []

    def _build_music(self, duration: float, out_path: Path) -> None:
        """Nappe ambiante synthétique, sans dépendance externe."""
        import wave
        import numpy as np

        sample_rate = 22050
        t = np.arange(int(duration * sample_rate)) / sample_rate
        signal = (0.15 * np.sin(2 * np.pi * 110 * t)
                  + 0.10 * np.sin(2 * np.pi * 165 * t)
                  + 0.08 * np.sin(2 * np.pi * 220 * t))
        signal *= 0.5 + 0.5 * np.sin(2 * np.pi * 0.05 * t)
        fade = np.ones(len(t))
        ramp = min(sample_rate, len(t) // 2)
        if ramp:
            fade[:ramp] = np.linspace(0, 1, ramp)
            fade[-ramp:] = np.linspace(1, 0, ramp)
        pcm = (np.clip(signal * fade, -1, 1) * 32767).astype(np.int16)
        with wave.open(str(out_path), "w") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(sample_rate)
            handle.writeframes(pcm.tobytes())

    def _build_video(self, audio_path: str, scenes: List[Dict[str, Any]],
                     out_path: Path, subtitles: List[Dict[str, Any]],
                     target_duration=None, extra_text: str = "") -> bool:
        """Assemble le montage avec FFmpeg : rapide, 9:16, durée minimale garantie."""
        width, height = get("agents.editor.resolution", [1080, 1920])
        width, height = int(width), int(height)
        fps = int(get("agents.editor.fps", 30))
        target = float(clamp_duration(target_duration or 60))

        out_dir = out_path.parent
        voice_duration = _probe_duration(audio_path) or 0.0
        if voice_duration <= 0 and subtitles:
            voice_duration = sum(
                max(float(s.get("end", 0)) - float(s.get("start", 0)), 0.0)
                for s in subtitles if isinstance(s, dict))
        # La vidéo s'étend toujours à la durée réelle de la voix (jamais tronquée).
        target = max(target, voice_duration if voice_duration > 0 else target)

        # Synchronisation sur les timings réels des segments voix quand ils sont disponibles.
        if subtitles and len(subtitles) == len(scenes):
            for scene, seg in zip(scenes, subtitles):
                try:
                    dur = float(seg.get("end", 0)) - float(seg.get("start", 0))
                except (TypeError, ValueError):
                    dur = 0.0
                scene["duration"] = max(dur, 0.5)
        else:
            weight = sum(float(s.get("duration") or 0) for s in scenes)
            base = voice_duration if voice_duration > 0 else target
            if weight > 0:
                for scene in scenes:
                    scene["duration"] = max(float(scene.get("duration") or 0) * base / weight, 0.5)
            else:
                for scene in scenes:
                    scene["duration"] = max(base / max(len(scenes), 1), 0.5)

        total = sum(float(s.get("duration") or 0) for s in scenes)
        deficit = max(0.0, target - total)
        extra_scene = None
        if deficit > 1.5:
            extra_scene = {"text": extra_text or "", "visual": "closing cinematic shot",
                           "duration": deficit, "speaker": ""}
        items = list(scenes) + ([extra_scene] if extra_scene else [])

        frames: List[Path] = []
        for index, scene in enumerate(items):
            source = out_dir / f"scene_{index}.jpg"
            if not source.exists():
                seed = f"{scene.get('visual') or 'scene'}-{index}"
                if not _fetch_scene_image(seed, source):
                    _gradient_image(source, index, width, height, (scene.get("text") or "")[:30])
            label = scene.get("text") or ""
            if scene.get("speaker"):
                label = f"{scene['speaker']} : {label}"
            frame = out_dir / f"frame_{index}.jpg"
            if not _cover_image(source, frame, width, height, label):
                _gradient_image(frame, index, width, height, (scene.get("text") or "")[:30])
            frames.append(frame)

        music_path = out_dir / "music.wav"
        try:
            self._build_music(target, music_path)
        except Exception as exc:
            logger.warning("musique indisponible: %s", exc)
            music_path = None

        command = [_ffmpeg_exe(), "-y"]
        for index, scene in enumerate(items):
            duration = max(float(scene["duration"]), 0.5)
            command += ["-framerate", str(fps), "-loop", "1", "-t", f"{duration:.3f}",
                        "-i", str(frames[index])]
        command += ["-i", audio_path]
        voice_index = len(items)
        if music_path:
            command += ["-i", str(music_path)]

        filters = []
        for index, scene in enumerate(items):
            duration = max(float(scene["duration"]), 0.5)
            filters.append(
                f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},"
                f"zoompan=z='min(zoom+0.0006,1.10)':x='iw/2-(iw/zoom/2)':"
                f"y='ih/2-(ih/zoom/2)':d=1:fps={fps}:s={width}x{height},setsar=1[v{index}]")
        filters.append("".join(f"[v{i}]" for i in range(len(items)))
                       + f"concat=n={len(items)}:v=1:a=0[vout]")
        filters.append(f"[{voice_index}:a]apad=whole_dur={target:.3f}[va]")
        if music_path:
            filters.append(f"[{voice_index + 1}:a]volume=0.18[ma]")
            filters.append("[va][ma]amix=inputs=2:duration=first:dropout_transition=0:"
                           "normalize=0[aout]")
        else:
            filters.append("[va]anull[aout]")

        command += ["-filter_complex", ";".join(filters), "-map", "[vout]", "-map", "[aout]",
                    "-t", f"{target:.3f}", "-r", str(fps), "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-movflags", "+faststart", str(out_path)]
        try:
            result = subprocess.run(command, capture_output=True, text=True)
        except Exception as exc:
            logger.exception("FFmpeg impossible à lancer: %s", exc)
            return False
        if result.returncode != 0:
            logger.error("FFmpeg a échoué: %s", (result.stderr or "")[-1500:])
            return False
        return out_path.exists() and out_path.stat().st_size > 1000

    @staticmethod
    def _normalize_scenes(script: Dict[str, Any]) -> List[Dict[str, Any]]:
        scenes = []
        for raw in script.get("scenes") or []:
            if isinstance(raw, str):
                raw = {"text": raw}
            if not isinstance(raw, dict):
                continue
            scenes.append({
                "text": raw.get("text") or raw.get("narration") or raw.get("line") or "",
                "visual": raw.get("visual") or raw.get("description") or raw.get("image") or "technology",
                "duration": raw.get("duration") or raw.get("duration_sec"),
                "speaker": raw.get("speaker") or "",
                "image_path": raw.get("image_path"),
            })
        if not scenes and script.get("full_text"):
            sentences = [s for s in re.split(r"(?<=[.!?])\s+", script["full_text"]) if s.strip()]
            scenes = [{"text": s, "visual": "technology", "duration": None, "speaker": ""}
                      for s in sentences[:24]]
        if not scenes:
            scenes = [{"text": "Bienvenue", "visual": "technology", "duration": None,
                       "speaker": ""}]
        return scenes

    @staticmethod
    def _make_thumb(thumb_path: Path, scene_img: Path, avatar_img: str) -> Path:
        from PIL import Image
        source = next((p for p in (scene_img, Path(avatar_img) if avatar_img else None)
                       if p and Path(p).exists()), None)
        try:
            if source:
                with Image.open(source) as img:
                    img.convert("RGB").resize((1080, 1920)).save(thumb_path, "JPEG")
                return thumb_path
        except Exception as exc:
            logger.warning("miniature indisponible: %s", exc)
        _gradient_image(thumb_path, 0, 1080, 1920, "AutoStudio")
        return thumb_path

    def run(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        voice = payload.get("voice") or {}
        audio_path = voice.get("audio_path", "")
        avatar_img = (payload.get("art_director") or {}).get("reference_image", "")
        target = payload.get("duration_seconds")
        if target is None:
            target = (payload.get("client") or {}).get("video_duration")
        if target is None:
            target = (payload.get("account") or {}).get("video_duration")
        target = clamp_duration(target)

        script = (payload.get("scriptwriter") or {}).get("script", {})
        scenes = self._normalize_scenes(script)
        project_id = payload.get("project_id") or payload.get("client_id")
        out_dir = self._out_dir(project_id)
        out_path = out_dir / "final.mp4"

        subtitles = voice.get("segments") or []
        if not subtitles:
            subtitles = self._transcribe(audio_path)
        extra_text = (script.get("structure") or {}).get("ending") or script.get("cta", "")
        ok = bool(audio_path) and self._build_video(audio_path, scenes, out_path, subtitles,
                                                    target, extra_text)
        thumb = self._make_thumb(out_dir / "thumb.jpg", out_dir / "scene_0.jpg", avatar_img)
        return {"video_path": str(out_path) if ok else "",
                "thumbnail_path": str(thumb),
                "subtitles": subtitles,
                "duration": round(_probe_duration(str(out_path)), 2) if ok else 0.0,
                "scenes": len(scenes), "ok": ok}

    def validate(self, result):
        if not result.get("ok"):
            return False, "montage échoué"
        if float(result.get("duration") or 0) < 49.5:
            return False, "vidéo plus courte que 50 secondes"
        return True, "vidéo générée"
