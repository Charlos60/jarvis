# J.A.R.V.I.S.
**Just A Rather Very Intelligent System** — Asistente de IA por voz para Linux, impulsado por Claude (Anthropic).

---

## Características

- Activación por voz mediante hotkey
- Motor de IA: Claude Sonnet con uso de herramientas
- Búsqueda web real con DuckDuckGo
- Lectura de páginas web, PDFs e imágenes
- Agente para tareas complejas: investigaciones, generación de documentos
- TTS local con Piper (sin latencia de red) + edge-tts como respaldo
- Historial de conversaciones persistente

---

## Requisitos del sistema

- Linux (probado en Arch / CachyOS)
- Python 3.10+
- `mpv` para reproducción de audio
- `notify-send` para notificaciones de escritorio

```bash
# Arch / CachyOS
sudo pacman -S mpv libnotify
```

---

## Instalación

### 1. Clonar el repositorio

```bash
git clone https://github.com/Charlos60/jarvis
cd jarvis
```

### 2. Instalar dependencias Python

```bash
pip install -r requirements.txt
```

### 3. Configurar la API Key de Anthropic

Obtén tu API key en https://console.anthropic.com

Agrégala a tu archivo de configuración del shell:

```bash
# Para bash (~/.bashrc)
echo 'export ANTHROPIC_API_KEY="sk-ant-..."' >> ~/.bashrc
source ~/.bashrc

# Para zsh (~/.zshrc)
echo 'export ANTHROPIC_API_KEY="sk-ant-..."' >> ~/.zshrc
source ~/.zshrc

# Para fish (~/.config/fish/config.fish)
echo 'set -x ANTHROPIC_API_KEY "sk-ant-..."' >> ~/.config/fish/config.fish
source ~/.config/fish/config.fish
```

Reemplaza `sk-ant-...` con tu clave real.

### 4. Instalar Piper TTS (síntesis de voz local)

Piper permite que Jarvis hable sin depender de servidores externos.

```bash
pip install piper-tts
```

Luego descarga la voz en español:

```bash
mkdir -p voices

# Voz principal (España, hombre)
curl -L -o voices/es_ES-davefx-medium.onnx \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx"

curl -L -o voices/es_ES-davefx-medium.onnx.json \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx.json"
```

> Si prefieres otra voz, consulta el catálogo completo en
> https://huggingface.co/rhasspy/piper-voices

---

## Uso

### Modo interactivo (texto)

```bash
python jarvis.py --text
```

### Modo voz (micrófono)

```bash
python jarvis.py
```

Presiona **Enter** para hablar. Ctrl+C para salir.

### Modo daemon (segundo plano + hotkey)

El daemon corre en segundo plano y se activa mediante un trigger:

```bash
# Iniciar el daemon
python daemon.py &

# Activar desde otra terminal o atajo de teclado
python trigger.py
```

Para activarlo con un hotkey en Hyprland, agrega a `~/.config/hypr/bindings.conf`:

```
bind = SUPER, J, exec, python ~/jarvis/trigger.py
```

---

## Estructura del proyecto

```
jarvis/
├── daemon.py        # Daemon de fondo (socket + activación por hotkey)
├── jarvis.py        # Modo interactivo (texto y voz)
├── agent.py         # Agente para tareas complejas (investigación, documentos)
├── tools.py         # Herramientas: búsqueda web, archivos, sistema, imágenes
├── voice.py         # STT (Whisper) + TTS (Piper / edge-tts)
├── config.py        # Configuración: modelo, voz, prompts
├── trigger.py       # Cliente del daemon (envía señal de activación)
├── voices/          # Modelos de voz Piper (no incluidos, descargar aparte)
└── requirements.txt
```

---

## Configuración

Edita `config.py` para personalizar:

| Variable | Descripción | Default |
|----------|-------------|---------|
| `TTS_VOICE` | Voz de edge-tts (respaldo) | `es-ES-AlvaroNeural` |
| `WHISPER_MODEL` | Modelo de transcripción | `tiny` |
| `SILENCE_THRESHOLD` | Sensibilidad del micrófono | `0.015` |
| `SILENCE_DURATION` | Segundos de silencio para cortar | `1.5` |
| `MAX_HISTORY_MESSAGES` | Mensajes de historial en memoria | `40` |
