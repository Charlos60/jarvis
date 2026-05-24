#!/usr/bin/env python3
"""
TaskAgent — agente estructurado para Jarvis.
Arquitectura: Clasificar → Planificar → Ejecutar paso a paso → Verificar.
"""

import os
import re
import json
import time
import anthropic

from tools import web_search, fetch_webpage, write_file, append_file, run_command, open_application, read_pdf, analyze_image

# ANSI colors
C = "\033[96m"
Y = "\033[93m"
G = "\033[92m"
R = "\033[91m"
B = "\033[1m"
E = "\033[0m"

_CLASSIFIER_PROMPT = """\
Determina si la instrucción del usuario requiere crear o guardar un archivo/documento en el sistema.

Responde ÚNICAMENTE con una palabra: COMPLEJA o SIMPLE.

COMPLEJA solo si el usuario pide explícitamente:
- Crear, escribir, guardar o generar un documento, informe, reporte, resumen, archivo o nota
- Investigar un tema Y dejar constancia escrita del resultado
- Ejemplos: "investiga X y crea un documento", "genera un informe sobre Y", "guarda un reporte de Z"

SIMPLE en todos los demás casos:
- Preguntas de información (clima, fecha, hora, noticias, datos, definiciones)
- Búsquedas web sin necesidad de guardar resultado
- Controlar el sistema (volumen, brillo, apps)
- Preguntas generales, conversación, cálculos
- Ejemplos: "¿qué clima hay en X?", "¿cuál es la fecha?", "abre spotify", "busca noticias de Y"

Ante la duda, responde SIMPLE."""

_PLANNER_PROMPT = """\
Eres un planificador de tareas para un asistente de IA en Linux.
El usuario te da una instrucción. Devuelve SOLO un array JSON con los pasos necesarios.

Cada paso tiene esta forma exacta:
{"step": "nombre corto", "action": "ACCION", "params": {}, "description": "qué hacer"}

Acciones disponibles:
- "web_search"       → params: {"query": "...", "max_results": 6}   (busca en internet con DuckDuckGo)
- "fetch_webpage"    → params: {"url": "..."}                        (lee el contenido completo de una URL)
- "read_pdf"         → params: {"path": "~/..."}                     (extrae texto de un PDF)
- "analyze_image"    → params: {"path": "...", "question": "..."}    (analiza una imagen con IA)
- "generate"         → params: {"prompt": "..."}                     (Claude redacta el documento/texto final con los datos recopilados)
- "write_file"       → params: {"path": "~/...", "content": "{{generated}}"}
- "append_file"      → params: {"path": "~/...", "content": "{{generated}}"}
- "run_command"      → params: {"command": "..."}
- "open_application" → params: {"app_name": "..."}

Reglas CRÍTICAS:
- Máximo 8 pasos.
- NUNCA uses run_command para ejecutar scripts ni convertir formatos. NUNCA generes código Python.
- Para crear un documento/informe: web_search (1-2 veces) → fetch_webpage (1-2 veces) → generate → write_file → open_application. Solo eso.
- El action "generate" redacta directamente el contenido del documento en markdown.
- El action "write_file" guarda en .md o .txt, NUNCA en .py ni .docx.
- open_application siempre debe abrir el mismo archivo que write_file guardó (misma ruta).
- En write_file usa content "{{generated}}" cuando el contenido viene del paso generate anterior.
- Usa ~/Documentos/ para guardar documentos del usuario.
- Devuelve SOLO el JSON, sin explicaciones ni bloques de código markdown."""

_GENERATE_SYSTEM = """\
Eres un experto redactor e investigador. Genera el contenido solicitado en español, de forma completa, detallada y profesional.
Usa toda la información recopilada para producir un documento de alta calidad.
Devuelve ÚNICAMENTE el contenido final, sin explicaciones previas ni comentarios al final."""


def _api_call_with_retry(fn, retries=4, base_wait=10):
    """Reintenta llamadas a la API ante errores 529 (sobrecarga) u otros errores de red."""
    for attempt in range(retries):
        try:
            return fn()
        except anthropic.APIStatusError as e:
            if e.status_code == 529 and attempt < retries - 1:
                wait = base_wait * (2 ** attempt)
                print(f"{Y}[JARVIS] API sobrecargada (529). Reintentando en {wait}s...{E}", flush=True)
                time.sleep(wait)
            else:
                raise
        except (anthropic.APIConnectionError, anthropic.APITimeoutError):
            if attempt < retries - 1:
                wait = base_wait * (2 ** attempt)
                print(f"{Y}[JARVIS] Error de conexión. Reintentando en {wait}s...{E}", flush=True)
                time.sleep(wait)
            else:
                raise
    raise RuntimeError("Máximo de reintentos alcanzado.")


class TaskAgent:
    def __init__(self, api_key: str, notify_fn=None):
        self.client = anthropic.Anthropic(api_key=api_key)
        self._notify = notify_fn or (lambda title, body="": None)

    # ── Clasificador ───────────────────────────────────────────────────────────

    def is_complex(self, instruction: str) -> bool:
        resp = _api_call_with_retry(lambda: self.client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=5,
            system=_CLASSIFIER_PROMPT,
            messages=[{"role": "user", "content": instruction}],
        ))
        answer = resp.content[0].text.strip().upper()
        return "COMPLEJA" in answer

    # ── Planificador ───────────────────────────────────────────────────────────

    def plan(self, instruction: str) -> list[dict]:
        resp = _api_call_with_retry(lambda: self.client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=2500,
            system=_PLANNER_PROMPT,
            messages=[{"role": "user", "content": instruction}],
        ))
        text = resp.content[0].text.strip()
        print(f"{Y}[AGENTE] Respuesta del planner:{E}\n{text[:500]}\n", flush=True)
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if not match:
            print(f"{R}[AGENTE] No se encontró JSON en la respuesta del planner.{E}", flush=True)
            return []
        try:
            return json.loads(match.group())
        except json.JSONDecodeError as e:
            print(f"{R}[AGENTE] Error parseando JSON del planner: {e}{E}", flush=True)
            print(f"{R}[AGENTE] JSON recibido: {match.group()[:300]}{E}", flush=True)
            return []

    # ── Ejecutor ───────────────────────────────────────────────────────────────

    def _execute_step(self, step: dict, context: dict) -> str:
        action = step.get("action", "")
        params = step.get("params", {})

        if action == "web_search":
            query = params.get("query", step.get("description", ""))
            max_results = params.get("max_results", 6)
            print(f"{Y}  → web_search: {query[:80]}{E}", flush=True)
            result = web_search(query, max_results=max_results)
            if "error" in result:
                return f"Error en búsqueda: {result['error']}"
            snippets = []
            urls = []
            for r in result.get("results", []):
                snippets.append(f"[{r['title']}]\nURL: {r.get('url', '')}\n{r['snippet']}")
                if r.get("url"):
                    urls.append(r["url"])
            output = "\n\n".join(snippets) if snippets else "Sin resultados."
            context.setdefault("research", []).append(output)
            context.setdefault("urls", []).extend(urls)
            return output[:400] + "..." if len(output) > 400 else output

        elif action == "fetch_webpage":
            url = params.get("url", "")
            if not url and context.get("urls"):
                url = context["urls"][0]
            print(f"{Y}  → fetch_webpage: {url[:80]}{E}", flush=True)
            result = fetch_webpage(url)
            if "error" in result:
                return f"Error al leer página: {result['error']}"
            content = result.get("content", "")
            context.setdefault("research", []).append(f"[Contenido de {url}]\n{content}")
            return f"Página leída: {len(content)} caracteres obtenidos."

        elif action == "read_pdf":
            path = params.get("path", "")
            print(f"{Y}  → read_pdf: {path}{E}", flush=True)
            result = read_pdf(path)
            if "error" in result:
                return f"Error al leer PDF: {result['error']}"
            content = result.get("content", "")
            pages = result.get("pages", 0)
            context.setdefault("research", []).append(f"[PDF: {path} — {pages} páginas]\n{content}")
            return f"PDF leído: {pages} páginas, {len(content)} caracteres."

        elif action == "analyze_image":
            path = params.get("path", "")
            question = params.get("question", "Describe esta imagen en detalle en español")
            print(f"{Y}  → analyze_image: {path[:60]}{E}", flush=True)
            result = analyze_image(path, question)
            if "error" in result:
                return f"Error al analizar imagen: {result['error']}"
            description = result.get("description", "")
            context.setdefault("research", []).append(f"[Análisis de imagen: {path}]\n{description}")
            context["generated"] = description
            return f"Imagen analizada: {description[:200]}..."

        elif action == "generate":
            prompt = params.get("prompt", step.get("description", ""))
            research = "\n\n---\n\n".join(context.get("research", []))
            full_prompt = f"{prompt}\n\nInformación recopilada:\n{research[:12000]}" if research else prompt
            print(f"{Y}  → generate: generando contenido...{E}", flush=True)
            resp = _api_call_with_retry(lambda: self.client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=6000,
                system=_GENERATE_SYSTEM,
                messages=[{"role": "user", "content": full_prompt}],
            ))
            generated = resp.content[0].text
            context["generated"] = generated
            return f"Contenido generado ({len(generated)} caracteres)"

        elif action == "write_file":
            path = params.get("path", "~/output.txt")
            content = params.get("content", "")
            if content == "{{generated}}" or not content.strip():
                content = context.get("generated", "")
            if not content:
                return "Sin contenido para escribir."
            print(f"{Y}  → write_file: {path}{E}", flush=True)
            result = write_file(path, content)
            real_path = os.path.expanduser(path)
            if os.path.exists(real_path):
                context["last_file"] = real_path
                return f"Archivo guardado: {real_path} ({os.path.getsize(real_path)} bytes)"
            return f"Error al guardar: {result}"

        elif action == "append_file":
            path = params.get("path", "~/output.txt")
            content = params.get("content", "")
            if content == "{{generated}}" or not content.strip():
                content = context.get("generated", "")
            if not content:
                return "Sin contenido para agregar."
            print(f"{Y}  → append_file: {path}{E}", flush=True)
            append_file(path, content)
            return f"Contenido agregado a {path}"

        elif action == "run_command":
            cmd = params.get("command", "")
            if "{{last_file}}" in cmd:
                cmd = cmd.replace("{{last_file}}", context.get("last_file", ""))
            print(f"{Y}  → run_command: {cmd[:80]}{E}", flush=True)
            result = run_command(cmd)
            return result.get("stdout", "") or result.get("stderr", "") or "Comando ejecutado."

        elif action == "open_application":
            app = params.get("app_name", "")
            if "{{last_file}}" in app:
                app = app.replace("{{last_file}}", context.get("last_file", ""))
            print(f"{Y}  → open_application: {app}{E}", flush=True)
            result = open_application(app)
            return result.get("message", str(result))

        return f"Acción desconocida: {action}"

    # ── Orquestador principal ──────────────────────────────────────────────────

    def run(self, instruction: str) -> str:
        print(f"\n{Y}[AGENTE] Planificando...{E}", flush=True)
        self._notify("J.A.R.V.I.S.", "Generando plan...")
        steps = self.plan(instruction)

        if not steps:
            print(f"{R}[AGENTE] Plan vacío — ejecutando directamente.{E}", flush=True)
            self._notify("J.A.R.V.I.S.", "Procesando tarea...")
            resp = _api_call_with_retry(lambda: self.client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=4096,
                system=_GENERATE_SYSTEM,
                messages=[{"role": "user", "content": instruction}],
            ))
            return resp.content[0].text

        print(f"{B}[AGENTE] Plan ({len(steps)} pasos):{E}")
        for i, s in enumerate(steps, 1):
            print(f"  {i}. {s.get('step', s.get('action', '?'))}")
        print()
        self._notify("J.A.R.V.I.S.", f"Iniciando {len(steps)} pasos...")

        _ACTION_LABELS = {
            "web_search": "Buscando en internet",
            "fetch_webpage": "Leyendo página web",
            "read_pdf": "Leyendo PDF",
            "analyze_image": "Analizando imagen",
            "generate": "Redactando documento",
            "write_file": "Guardando archivo",
            "append_file": "Guardando archivo",
            "run_command": "Ejecutando comando",
            "open_application": "Abriendo aplicación",
        }

        context: dict = {}
        results: list[str] = []

        for i, step in enumerate(steps, 1):
            name = step.get("step", step.get("action", f"paso {i}"))
            action = step.get("action", "")
            label = _ACTION_LABELS.get(action, action)
            print(f"{C}[AGENTE] Paso {i}/{len(steps)}: {name}{E}")
            self._notify(f"Paso {i}/{len(steps)}", label)
            try:
                result = self._execute_step(step, context)
                print(f"{G}  [OK] {result[:120]}{E}\n")
                results.append(f"Paso {i} ({name}): {result}")
            except Exception as ex:
                msg = f"Error en {name}: {ex}"
                print(f"{R}  [ERROR] {msg}{E}\n")
                results.append(msg)

        last_file = context.get("last_file")
        if last_file:
            self._notify("J.A.R.V.I.S.", f"✓ Guardado en {os.path.basename(last_file)}")
            return f"Tarea completada. Archivo en {last_file}."
        self._notify("J.A.R.V.I.S.", "Tarea completada")
        return "Tarea completada."
