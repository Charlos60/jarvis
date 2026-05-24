#!/usr/bin/env bash
set -e

echo "=== Instalando dependencias de J.A.R.V.I.S. ==="
pip install -r requirements.txt

echo ""
echo "=== Instalación completa ==="
echo ""
echo "Configura tu API key antes de ejecutar:"
echo "  export ANTHROPIC_API_KEY='sk-ant-...'"
echo ""
echo "Para arrancar:"
echo "  python jarvis.py          # modo voz (micrófono)"
echo "  python jarvis.py --text   # modo texto (teclado)"
