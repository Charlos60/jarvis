import asyncio
import os
import queue
import re
import tempfile
import threading
import subprocess
import numpy as np
import sounddevice as sd
import scipy.io.wavfile as wavfile
import edge_tts
from faster_whisper import WhisperModel
from config import SAMPLE_RATE, SILENCE_THRESHOLD, SILENCE_DURATION, MAX_RECORD_SECONDS, WHISPER_MODEL

_whisper_model = None
_piper_voice = None

PIPER_MODEL = os.path.expanduser("~/jarvis/voices/es_ES-davefx-medium.onnx")

# ── STT ───────────────────────────────────────────────────────────────────────

def load_whisper():
    global _whisper_model
    if _whisper_model is None:
        print("\033[93m[JARVIS] Cargando modelo de voz (primera vez puede tardar)...\033[0m")
        _whisper_model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
        print("\033[92m[JARVIS] Modelo listo.\033[0m")
    return _whisper_model


def record_until_silence() -> np.ndarray | None:
    chunk_size = int(SAMPLE_RATE * 0.1)
    max_chunks = int(MAX_RECORD_SECONDS / 0.1)
    silence_chunks_needed = int(SILENCE_DURATION / 0.1)

    audio_chunks = []
    silent_count = 0
    started = False

    print("\033[96m[JARVIS] Escuchando...\033[0m", flush=True)

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
        for _ in range(max_chunks):
            chunk, _ = stream.read(chunk_size)
            energy = float(np.sqrt(np.mean(chunk ** 2)))

            if energy > SILENCE_THRESHOLD:
                started = True
                silent_count = 0
                audio_chunks.append(chunk.copy())
            elif started:
                audio_chunks.append(chunk.copy())
                silent_count += 1
                if silent_count >= silence_chunks_needed:
                    break

    if not started or not audio_chunks:
        return None

    return np.concatenate(audio_chunks, axis=0)


def transcribe(audio: np.ndarray) -> str:
    model = load_whisper()

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name

    audio_int16 = (audio * 32767).astype(np.int16)
    wavfile.write(tmp_path, SAMPLE_RATE, audio_int16)

    segments, _ = model.transcribe(tmp_path, beam_size=1, language="es")
    text = " ".join(seg.text for seg in segments).strip()

    os.unlink(tmp_path)
    return text


# ── TTS — Piper (local, ~100ms) ───────────────────────────────────────────────

def _piper_available() -> bool:
    try:
        import piper as _p  # noqa: F401
        return os.path.exists(PIPER_MODEL)
    except ImportError:
        return False


def _load_piper_voice():
    global _piper_voice
    if _piper_voice is None:
        from piper import PiperVoice
        print("\033[93m[JARVIS] Cargando voz piper...\033[0m", flush=True)
        _piper_voice = PiperVoice.load(PIPER_MODEL)
    return _piper_voice


def _speak_piper(text: str):
    """Sintetiza con piper a archivo temporal y reproduce con mpv. Sin red, ~100ms."""
    import wave
    voice = _load_piper_voice()
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = tmp.name
    with wave.open(tmp_path, "wb") as wav_file:
        voice.synthesize_wav(text, wav_file, set_wav_format=True)
    subprocess.run(
        ["mpv", "--no-terminal", "--really-quiet", tmp_path],
        stderr=subprocess.DEVNULL,
    )
    os.unlink(tmp_path)


# ── TTS — Edge-TTS streaming (fallback, red con streaming) ───────────────────

def _cmd_exists(cmd: str) -> bool:
    return subprocess.run(["which", cmd], capture_output=True).returncode == 0


async def _speak_edge_streaming(text: str, voice: str):
    """Streaming edge-tts: empieza a reproducir en cuanto llegan los primeros bytes."""
    communicate = edge_tts.Communicate(text, voice)
    proc = subprocess.Popen(
        ["mpv", "--no-terminal", "--really-quiet", "--cache=yes", "-"],
        stdin=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                proc.stdin.write(chunk["data"])
        proc.stdin.close()
        proc.wait()
    except Exception:
        proc.kill()
        raise


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r'(?<=[.!?])\s+', text.strip())
    return [p.strip() for p in parts if p.strip()]


# ── TTS — Edge-TTS file (fallback final) ─────────────────────────────────────

async def _generate_audio(text: str, voice: str, path: str):
    await edge_tts.Communicate(text, voice).save(path)


def _speak_edge_file(text: str, voice: str):
    sentences = _split_sentences(text)
    if not sentences:
        return

    audio_q: queue.Queue = queue.Queue()

    def generate():
        for s in sentences:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                path = tmp.name
            asyncio.run(_generate_audio(s, voice, path))
            audio_q.put(path)
        audio_q.put(None)

    threading.Thread(target=generate, daemon=True).start()

    while True:
        path = audio_q.get()
        if path is None:
            break
        player = "mpv" if _cmd_exists("mpv") else "ffplay"
        if player == "mpv":
            subprocess.run(["mpv", "--no-terminal", "--really-quiet", path], check=False)
        else:
            subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path], check=False)
        os.unlink(path)


# ── speak() — punto de entrada principal ─────────────────────────────────────

def speak(text: str, voice: str):
    if not text.strip():
        return

    # 1. Piper local (preferido — sin red, ~100ms)
    if _piper_available():
        try:
            _speak_piper(text)
            return
        except Exception as e:
            print(f"\033[93m[JARVIS] Piper falló ({e}), usando edge-tts...\033[0m", flush=True)

    # 2. Edge-TTS streaming (inicia antes de terminar de descargar)
    try:
        asyncio.run(_speak_edge_streaming(text, voice))
        return
    except Exception as e:
        print(f"\033[93m[JARVIS] Edge streaming falló ({e}), usando modo archivo...\033[0m", flush=True)

    # 3. Edge-TTS por archivo (fallback final)
    _speak_edge_file(text, voice)
