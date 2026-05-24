#!/usr/bin/env python3
"""Prueba voces de Edge TTS. Uso: python3 test_voice.py [voz]"""

import asyncio
import os
import subprocess
import sys
import tempfile
import edge_tts

FRASE = "Buenas tardes, señor. Todos los sistemas están operativos y listos para su uso."

VOCES = {
    "España":         ["es-ES-AlvaroNeural", "es-ES-ElviraNeural"],
    "México":         ["es-MX-JorgeNeural",  "es-MX-DaliaNeural"],
    "Argentina":      ["es-AR-TomasNeural",  "es-AR-ElenaNeural"],
    "Colombia":       ["es-CO-GonzaloNeural","es-CO-SalomeNeural"],
    "Estados Unidos": ["es-US-AlonsoNeural", "es-US-PalomaNeural"],
    "Chile":          ["es-CL-LorenzoNeural","es-CL-CatalinaNeural"],
    "Venezuela":      ["es-VE-SebastianNeural","es-VE-PaolaNeural"],
}


def _cmd_exists(cmd):
    return subprocess.run(["which", cmd], capture_output=True).returncode == 0


async def play(voice):
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        tmp_path = tmp.name
    await edge_tts.Communicate(FRASE, voice).save(tmp_path)
    player = "mpv" if _cmd_exists("mpv") else "ffplay"
    if player == "mpv":
        subprocess.run(["mpv", "--no-terminal", "--really-quiet", tmp_path], check=False)
    else:
        subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", tmp_path], check=False)
    os.unlink(tmp_path)


def main():
    if len(sys.argv) > 1:
        voice = sys.argv[1]
        print(f"Probando: {voice}")
        asyncio.run(play(voice))
        return

    for region, voices in VOCES.items():
        for voice in voices:
            print(f"\n[{region}] {voice}")
            input("  Presiona Enter para escuchar... ")
            asyncio.run(play(voice))
            ans = input("  ¿Usar esta voz en Jarvis? [s/N] ").strip().lower()
            if ans == "s":
                _set_voice(voice)
                return

    print("\nNinguna voz seleccionada. Edita TTS_VOICE en config.py manualmente.")


def _set_voice(voice):
    cfg = os.path.join(os.path.dirname(__file__), "config.py")
    with open(cfg) as f:
        content = f.read()

    lines = content.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("TTS_VOICE ="):
            lines[i] = f'TTS_VOICE = "{voice}"'
            break

    with open(cfg, "w") as f:
        f.write("\n".join(lines) + "\n")

    print(f"\nVoz actualizada a: {voice}")
    print("Reinicia Jarvis para aplicar el cambio.")


if __name__ == "__main__":
    main()
