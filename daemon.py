#!/usr/bin/env python3
"""
J.A.R.V.I.S. Daemon — corre en segundo plano, activado por trigger.py
"""

import os
import sys
import socket
import threading
import subprocess
import json
import time
import datetime
import anthropic

from voice import record_until_silence, transcribe, speak, load_whisper
from tools import TOOLS, TOOL_FUNCTIONS
from config import SYSTEM_PROMPT, TTS_VOICE, MAX_HISTORY_MESSAGES
from jarvis import _trim_history
from agent import TaskAgent, _api_call_with_retry

SOCKET_PATH = "/tmp/jarvis.sock"
HISTORY_PATH = os.path.expanduser("~/jarvis/history.jsonl")


def notify(title, body="", urgency="normal"):
    subprocess.run(
        ["notify-send", "-u", urgency, "-t", "3000", title, body],
        capture_output=True,
    )


def save_to_history(user_text: str, reply: str, mode: str = "chat"):
    entry = {
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
        "user": user_text,
        "reply": reply,
    }
    with open(HISTORY_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


class JarvisDaemon:
    def __init__(self):
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            notify("J.A.R.V.I.S.", "ANTHROPIC_API_KEY no encontrada", "critical")
            sys.exit(1)

        self.client = anthropic.Anthropic(api_key=api_key)
        self.agent = TaskAgent(api_key, notify_fn=notify)
        self.history: list[dict] = []
        self.busy = False
        self._lock = threading.Lock()

        load_whisper()
        from voice import _piper_available, _load_piper_voice
        if _piper_available():
            _load_piper_voice()
        notify("J.A.R.V.I.S.", "Sistema en línea")
        speak("Sistema en línea. Listo para asistirle, señor.", TTS_VOICE)

    # ── Claude ────────────────────────────────────────────────────────────────

    def _dispatch_tool(self, name: str, inputs: dict) -> str:
        fn = TOOL_FUNCTIONS.get(name)
        if fn is None:
            return json.dumps({"error": f"Herramienta desconocida: {name}"})
        try:
            return json.dumps(fn(**inputs), ensure_ascii=False)
        except Exception as e:
            return json.dumps({"error": str(e)})

    def chat(self, user_text: str) -> str:
        self.history.append({"role": "user", "content": user_text})

        while True:
            response = _api_call_with_retry(lambda: self.client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=self.history,
            ))

            if response.stop_reason == "tool_use":
                self.history.append({"role": "assistant", "content": response.content})
                tool_results = []
                for block in response.content:
                    if block.type != "tool_use":
                        continue
                    result = self._dispatch_tool(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    })
                self.history.append({"role": "user", "content": tool_results})
                continue

            reply = "".join(b.text for b in response.content if hasattr(b, "text"))
            self.history.append({"role": "assistant", "content": reply})
            self.history = _trim_history(self.history, MAX_HISTORY_MESSAGES)
            return reply

    # ── Activación ────────────────────────────────────────────────────────────

    def handle_activation(self):
        with self._lock:
            if self.busy:
                notify("J.A.R.V.I.S.", "Aún procesando...", "low")
                return
            self.busy = True

        try:
            notify("J.A.R.V.I.S.", "Escuchando...")
            audio = record_until_silence()

            if audio is None:
                notify("J.A.R.V.I.S.", "No detecté audio")
                return

            notify("J.A.R.V.I.S.", "Procesando...")
            text = transcribe(audio)

            if not text.strip():
                speak("No pude entender lo que dijo, señor.", TTS_VOICE)
                return

            if self.agent.is_complex(text):
                notify("J.A.R.V.I.S.", "Tarea compleja — investigando...")
                reply = self.agent.run(text)
                save_to_history(text, reply, mode="agent")
            else:
                reply = self.chat(text)
                save_to_history(text, reply, mode="chat")

            speak(reply, TTS_VOICE)

        except anthropic.APIStatusError as e:
            if e.status_code == 529:
                notify("J.A.R.V.I.S.", "Servidores ocupados, intente en un momento", "normal")
                speak("Los servidores están ocupados, señor. Intente en un momento.", TTS_VOICE)
            else:
                tb = __import__("traceback").format_exc()
                with open(os.path.expanduser("~/jarvis/error.log"), "a") as f:
                    f.write(f"\n--- {datetime.datetime.now()} ---\n{tb}\n")
                notify("J.A.R.V.I.S.", f"Error API: {e.status_code}", "critical")
                speak("Hubo un error con la API, señor.", TTS_VOICE)
        except Exception as e:
            tb = __import__("traceback").format_exc()
            with open(os.path.expanduser("~/jarvis/error.log"), "a") as f:
                f.write(f"\n--- {datetime.datetime.now()} ---\n{tb}\n")
            notify("J.A.R.V.I.S.", f"Error: {e}", "critical")
            speak("Hubo un error, señor.", TTS_VOICE)
        finally:
            with self._lock:
                self.busy = False

    # ── Socket loop ───────────────────────────────────────────────────────────

    def run(self):
        if os.path.exists(SOCKET_PATH):
            os.unlink(SOCKET_PATH)

        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(SOCKET_PATH)
        server.listen(5)

        print(f"[JARVIS] Daemon escuchando en {SOCKET_PATH}", flush=True)

        while True:
            conn, _ = server.accept()
            cmd = conn.recv(64).decode().strip()
            conn.close()

            if cmd == "activate":
                threading.Thread(target=self.handle_activation, daemon=True).start()
            elif cmd == "quit":
                speak("Hasta luego, señor.", TTS_VOICE)
                break


if __name__ == "__main__":
    JarvisDaemon().run()
