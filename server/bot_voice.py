"""Bot voice synthesis using edge-tts. Generates MP3 audio from text, returns base64-encoded data."""

import asyncio
import base64
import io
import logging

logger = logging.getLogger("bot_voice")

_tts_available = False
try:
    import edge_tts
    _tts_available = True
except ImportError:
    logger.warning("edge-tts not installed — bot voice disabled")


async def synthesize_speech(text: str, voice: str = "fr-FR-DeniseNeural") -> str | None:
    """Generate speech from text and return base64-encoded MP3, or None on failure."""
    if not _tts_available:
        return None

    try:
        communicate = edge_tts.Communicate(text, voice)
        audio_data = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_data.write(chunk["data"])
        
        audio_bytes = audio_data.getvalue()
        if not audio_bytes:
            logger.warning("edge-tts returned empty audio")
            return None

        encoded = base64.b64encode(audio_bytes).decode("ascii")
        logger.debug(f"TTS generated {len(audio_bytes)} bytes for: {text[:50]}...")
        return encoded

    except Exception as e:
        logger.error(f"TTS synthesis failed: {e}")
        return None
