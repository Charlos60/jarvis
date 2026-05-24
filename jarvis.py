#!/usr/bin/env python3
"""
J.A.R.V.I.S. - Asistente de IA por voz para Linux
Presiona ENTER para hablar. Ctrl+C para salir.
"""

import os
import sys
import json
import time
import signal
import argparse
import traceback
import anthropic

from config import SYSTEM_PROMPT, TTS_VOICE, MAX_HISTORY_MESSAGES
from voice import record_until_silence, transcribe, speak, load_whisper
from tools import TOOLS, TOOL_FUNCTIONS
from agent import TaskAgent

# ANSI colors
C = "\033[96m"   # cyan   — JARVIS output
Y = "\033[93m"   # yellow — processing / tool calls
G = "\033[92m"   # green  — user input echo
R = "\033[91m"   # red    — errors
B = "\033[1m"    # bold
E = "\033[0m"    # reset


def _trim_history(history: list[dict], max_messages: int) -> list[dict]:
    if len(history) <= max_messages:
        return history
    trimmed = history[-max_messages:]
    # Advance past any leading assistant messages or orphaned tool_results
    # to ensure the first message is always a clean user text message.
    while trimmed:
        msg = trimmed[0]
        if msg["role"] != "user":
            trimmed.pop(0)
            continue
        content = msg["content"]
        is_tool_result = isinstance(content, list) and any(
            isinstance(item, dict) and item.get("type") == "tool_result"
            for item in content
        )
        if is_tool_result:
            trimmed.pop(0)
            continue
        break
    return trimmed


class Jarvis:
    def __init__(self, api_key: str):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.history: list[dict] = []
        self.agent = TaskAgent(api_key)

    def _dispatch_tool(self, name: str, inputs: dict) -> str:
        fn = TOOL_FUNCTIONS.get(name)
        if fn is None:
            return json.dumps({"error": f"Herramienta desconocida: {name}"})
        try:
            result = fn(**inputs)
        except Exception as e:
            result = {"error": str(e)}
        return json.dumps(result, ensure_ascii=False)

    def chat(self, user_text: str) -> str:
        self.history.append({"role": "user", "content": user_text})

        while True:
            chunks: list[str] = []

            with self.client.messages.stream(
                model="claude-sonnet-4-6",
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=self.history,
            ) as stream:
                for chunk in stream.text_stream:
                    print(chunk, end="", flush=True)
                    chunks.append(chunk)
                final = stream.get_final_message()

            if final.stop_reason == "tool_use":
                if chunks:
                    print()
                self.history.append({"role": "assistant", "content": final.content})

                tool_results = []
                for block in final.content:
                    if block.type != "tool_use":
                        continue
                    print(f"{Y}[HERRAMIENTA] {block.name}({json.dumps(block.input, ensure_ascii=False)[:120]}){E}")
                    result_str = self._dispatch_tool(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result_str,
                    })

                self.history.append({"role": "user", "content": tool_results})
                continue

            print()
            reply = "".join(chunks)
            self.history.append({"role": "assistant", "content": reply})

            self.history = _trim_history(self.history, MAX_HISTORY_MESSAGES)

            return reply


# ── Main loop ─────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="J.A.R.V.I.S. - Asistente IA por voz")
    parser.add_argument("--text", action="store_true", help="Modo texto (sin micrófono)")
    args = parser.parse_args()

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print(f"{R}[ERROR] Variable ANTHROPIC_API_KEY no encontrada.{E}")
        print("Ejecuta: export ANTHROPIC_API_KEY='tu-api-key'")
        sys.exit(1)

    jarvis = Jarvis(api_key)

    # Pre-load Whisper in voice mode
    if not args.text:
        load_whisper()

    print(f"\n{B}{'=' * 58}{E}")
    print(f"{B}  J.A.R.V.I.S. — Asistente de IA{E}")
    mode = "Modo texto: escribe tu mensaje" if args.text else "Presiona ENTER para hablar"
    print(f"  {mode}  |  Ctrl+C para salir")
    print(f"{B}{'=' * 58}{E}\n")

    def on_exit(sig, frame):
        print(f"\n{C}[JARVIS] Apagando sistemas...{E}")
        speak("Hasta luego, señor.", TTS_VOICE)
        sys.exit(0)

    signal.signal(signal.SIGINT, on_exit)

    speak("Sistema en línea. Listo para asistirle, señor.", TTS_VOICE)

    while True:
        try:
            if args.text:
                user_text = input(f"\n{G}Tú: {E}").strip()
                if not user_text:
                    continue
            else:
                input(f"\n  [{B}ENTER{E} para hablar] ")
                audio = record_until_silence()
                if audio is None:
                    print(f"{Y}[JARVIS] No detecté audio.{E}")
                    continue

                print(f"{Y}[JARVIS] Transcribiendo audio...{E}", flush=True)
                user_text = transcribe(audio)
                if not user_text:
                    speak("No pude entender lo que dijo, señor.", TTS_VOICE)
                    continue
                print(f"{G}[TÚ] {user_text}{E}")
                print(f"{Y}[JARVIS] Procesando con IA...{E}", flush=True)

            if jarvis.agent.is_complex(user_text):
                print(f"{Y}[JARVIS] Tarea compleja detectada. Usando agente...{E}\n")
                reply = jarvis.agent.run(user_text)
            else:
                print(f"{C}[JARVIS] ", end="", flush=True)
                reply = jarvis.chat(user_text)
            speak(reply, TTS_VOICE)

        except KeyboardInterrupt:
            on_exit(None, None)
        except anthropic.APIStatusError as e:
            if e.status_code == 529:
                print(f"\n{Y}[JARVIS] API sobrecargada. Intenta de nuevo en unos segundos.{E}")
                speak("Los servidores están ocupados, señor. Intente en un momento.", TTS_VOICE)
            else:
                print(f"\n{R}[ERROR API] {e.status_code}: {e.message}{E}")
        except Exception as e:
            import datetime
            print(f"\n{R}[ERROR] {e}{E}")
            tb = traceback.format_exc()
            log_path = os.path.expanduser("~/jarvis/error.log")
            with open(log_path, "a") as f:
                f.write(f"\n--- {datetime.datetime.now()} ---\n{tb}\n")
            print(f"{Y}[LOG] Error guardado en {log_path}{E}")
            speak("Hubo un error en el sistema, señor. Continuando.", TTS_VOICE)


if __name__ == "__main__":
    main()
