import subprocess
import os
import json
import re
import base64
import mimetypes
import psutil

# ── System tools ──────────────────────────────────────────────────────────────

def run_command(command: str, timeout: int = 30) -> dict:
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=timeout
        )
        return {
            "stdout": result.stdout.strip(),
            "stderr": result.stderr.strip(),
            "returncode": result.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"error": f"Comando tardó más de {timeout} segundos"}
    except Exception as e:
        return {"error": str(e)}


def open_application(app_name: str) -> dict:
    try:
        websites = {
            "youtube": "https://www.youtube.com",
            "gmail": "https://mail.google.com",
            "google": "https://www.google.com",
            "github": "https://www.github.com",
            "spotify": "https://open.spotify.com",
            "twitter": "https://www.twitter.com",
            "reddit": "https://www.reddit.com",
            "whatsapp": "https://web.whatsapp.com",
            "netflix": "https://www.netflix.com",
        }
        name_lower = app_name.strip().lower().split()[0]
        if name_lower.startswith("http://") or name_lower.startswith("https://"):
            cmd = ["xdg-open", app_name.strip()]
        elif name_lower in websites:
            cmd = ["xdg-open", websites[name_lower]]
        else:
            parts = app_name.split()
            parts[0] = parts[0].lower()
            cmd = parts
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return {"success": True, "message": f"Abriendo {app_name}"}
    except Exception as e:
        return {"error": str(e)}


# ── Web search (DuckDuckGo real) ───────────────────────────────────────────────

def web_search(query: str, max_results: int = 6) -> dict:
    try:
        from ddgs import DDGS
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=max_results):
                results.append({
                    "title": r.get("title", ""),
                    "url": r.get("href", ""),
                    "snippet": r.get("body", ""),
                })
        return {"results": results}
    except ImportError:
        return {"error": "ddgs no instalado. Ejecuta: pip install ddgs"}
    except Exception as e:
        return {"error": str(e), "results": []}


def fetch_webpage(url: str) -> dict:
    try:
        import requests
        from bs4 import BeautifulSoup

        headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"}
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
            tag.decompose()

        text = soup.get_text(separator="\n", strip=True)
        text = re.sub(r'\n{3,}', '\n\n', text)
        return {"url": url, "content": text[:15000]}
    except Exception as e:
        return {"error": str(e)}


# ── File tools ────────────────────────────────────────────────────────────────

def read_file(path: str) -> dict:
    try:
        path = os.path.expanduser(path)
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        return {"content": content[:15000]}
    except Exception as e:
        return {"error": str(e)}


def write_file(path: str, content: str) -> dict:
    try:
        path = os.path.expanduser(path)
        dir_name = os.path.dirname(path)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return {"success": True, "path": path}
    except Exception as e:
        return {"error": str(e)}


def append_file(path: str, content: str) -> dict:
    try:
        path = os.path.expanduser(path)
        dir_name = os.path.dirname(path)
        if dir_name:
            os.makedirs(dir_name, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(content)
        return {"success": True, "path": path}
    except Exception as e:
        return {"error": str(e)}


def read_pdf(path: str) -> dict:
    try:
        import pypdf
        path = os.path.expanduser(path)
        reader = pypdf.PdfReader(path)
        text = ""
        for i, page in enumerate(reader.pages):
            page_text = page.extract_text() or ""
            if page_text.strip():
                text += f"\n--- Página {i + 1} ---\n{page_text}"
        return {"pages": len(reader.pages), "content": text[:20000]}
    except ImportError:
        return {"error": "pypdf no instalado. Ejecuta: pip install pypdf"}
    except Exception as e:
        return {"error": str(e)}


def analyze_image(path: str, question: str = "Describe esta imagen en detalle en español") -> dict:
    try:
        import anthropic

        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            return {"error": "ANTHROPIC_API_KEY no encontrada"}

        path_expanded = os.path.expanduser(path)

        if path.startswith("http://") or path.startswith("https://"):
            import urllib.request
            with urllib.request.urlopen(path, timeout=15) as resp:
                image_data = base64.standard_b64encode(resp.read()).decode("utf-8")
            media_type = "image/jpeg"
        else:
            with open(path_expanded, "rb") as f:
                image_data = base64.standard_b64encode(f.read()).decode("utf-8")
            media_type = mimetypes.guess_type(path_expanded)[0] or "image/jpeg"

        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": image_data,
                        },
                    },
                    {"type": "text", "text": question},
                ],
            }],
        )
        return {"description": response.content[0].text}
    except ImportError:
        return {"error": "anthropic no instalado"}
    except Exception as e:
        return {"error": str(e)}


# ── System info ───────────────────────────────────────────────────────────────

def get_system_info() -> dict:
    try:
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        return {
            "cpu_percent": psutil.cpu_percent(interval=0),
            "memory_used_gb": round(mem.used / 1024**3, 2),
            "memory_total_gb": round(mem.total / 1024**3, 2),
            "memory_percent": mem.percent,
            "disk_used_gb": round(disk.used / 1024**3, 2),
            "disk_total_gb": round(disk.total / 1024**3, 2),
            "disk_percent": disk.percent,
        }
    except Exception as e:
        return {"error": str(e)}


def control_system(action: str, value: str = None) -> dict:
    cmds = {
        "volume_up": "pactl set-sink-volume @DEFAULT_SINK@ +10%",
        "volume_down": "pactl set-sink-volume @DEFAULT_SINK@ -10%",
        "volume_mute": "pactl set-sink-mute @DEFAULT_SINK@ toggle",
        "volume_set": f"pactl set-sink-volume @DEFAULT_SINK@ {value}%" if value else None,
        "brightness_up": "brightnessctl set +10%",
        "brightness_down": "brightnessctl set 10%-",
        "brightness_set": f"brightnessctl set {value}%" if value else None,
        "shutdown": "systemctl poweroff",
        "restart": "systemctl reboot",
        "suspend": "systemctl suspend",
        "lock": "loginctl lock-session",
    }
    cmd = cmds.get(action)
    if not cmd:
        return {"error": f"Acción desconocida: {action}"}
    return run_command(cmd)


# ── Claude tool schemas ───────────────────────────────────────────────────────

TOOL_FUNCTIONS = {
    "run_command": run_command,
    "open_application": open_application,
    "web_search": web_search,
    "fetch_webpage": fetch_webpage,
    "get_system_info": get_system_info,
    "control_system": control_system,
    "read_file": read_file,
    "write_file": write_file,
    "append_file": append_file,
    "read_pdf": read_pdf,
    "analyze_image": analyze_image,
}

TOOLS = [
    {
        "name": "run_command",
        "description": "Ejecuta un comando de terminal en el sistema Linux.",
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "El comando shell a ejecutar"},
                "timeout": {"type": "integer", "description": "Tiempo límite en segundos (default: 30)"},
            },
            "required": ["command"],
        },
    },
    {
        "name": "open_application",
        "description": "Abre una aplicación o sitio web en el sistema.",
        "input_schema": {
            "type": "object",
            "properties": {
                "app_name": {
                    "type": "string",
                    "description": "Ejecutable (ej: 'firefox', 'steam') o nombre de sitio web (ej: 'youtube', 'gmail') o URL completa (ej: 'https://...')",
                }
            },
            "required": ["app_name"],
        },
    },
    {
        "name": "web_search",
        "description": "Busca información en internet usando DuckDuckGo. Devuelve títulos, URLs y fragmentos de los resultados más relevantes.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "La consulta de búsqueda"},
                "max_results": {"type": "integer", "description": "Número de resultados (default: 6)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "fetch_webpage",
        "description": "Descarga y extrae el contenido de texto de cualquier página web dada su URL. Úsalo después de web_search para leer el contenido completo de un resultado.",
        "input_schema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "URL completa de la página a leer"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "get_system_info",
        "description": "Obtiene información en tiempo real del sistema: CPU, RAM, disco.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "control_system",
        "description": "Controla el sistema: volumen, brillo, apagado, reinicio, suspensión, bloqueo.",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "volume_up", "volume_down", "volume_mute", "volume_set",
                        "brightness_up", "brightness_down", "brightness_set",
                        "shutdown", "restart", "suspend", "lock",
                    ],
                    "description": "La acción a realizar",
                },
                "value": {
                    "type": "string",
                    "description": "Valor numérico para volume_set o brightness_set (ej: '50' para 50%)",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "read_file",
        "description": "Lee el contenido de un archivo de texto del sistema (hasta 15000 caracteres).",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Ruta al archivo (soporta ~)"}
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Escribe o sobreescribe un archivo con el contenido especificado.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Ruta al archivo (soporta ~)"},
                "content": {"type": "string", "description": "Contenido a escribir"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "append_file",
        "description": "Agrega contenido al final de un archivo sin borrar lo que ya tiene.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Ruta al archivo (soporta ~)"},
                "content": {"type": "string", "description": "Contenido a agregar al final del archivo"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "read_pdf",
        "description": "Lee y extrae el texto de un archivo PDF (hasta 20000 caracteres).",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Ruta al archivo PDF (soporta ~)"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "analyze_image",
        "description": "Analiza el contenido de una imagen usando visión IA. Acepta rutas locales o URLs.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Ruta local al archivo de imagen o URL"},
                "question": {"type": "string", "description": "Pregunta o instrucción sobre la imagen (default: descripción general)"},
            },
            "required": ["path"],
        },
    },
]
