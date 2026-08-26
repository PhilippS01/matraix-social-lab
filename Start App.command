#!/bin/zsh
set -e

cd "$(dirname "$0")"

# Keep every generated file inside this folder.
export XDG_CACHE_HOME="$PWD/cache/system"
export MPLCONFIGDIR="$PWD/cache/matplotlib"
export PYTHONPYCACHEPREFIX="$PWD/cache/pycache"
export HF_HOME="$PWD/models/huggingface"
mkdir -p "$XDG_CACHE_HOME" "$MPLCONFIGDIR" "$PYTHONPYCACHEPREFIX" "$HF_HOME"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 wurde nicht gefunden. Bitte zuerst Python 3 installieren."
  echo "https://www.python.org/downloads/"
  read "?Drücke Enter zum Schließen ..."
  exit 1
fi

if [[ ! -x ".venv/bin/python3" ]]; then
  echo "Die lokale Python-Umgebung wird einmalig eingerichtet ..."
  python3 -m venv .venv
fi

APP_PYTHON="$PWD/.venv/bin/python3"

if ! "$APP_PYTHON" -c "import numpy, pandas, pyarrow, sklearn, umap, torch, transformers, accelerate" >/dev/null 2>&1; then
  echo "Die benötigten Pakete werden einmalig installiert. Das kann dauern ..."
  "$APP_PYTHON" -m pip install --upgrade pip
  if ! "$APP_PYTHON" -m pip install -r requirements.txt; then
    echo ""
    echo "Die Installation ist fehlgeschlagen. Prüfe die Internetverbindung und starte erneut."
    read "?Drücke Enter zum Schließen ..."
    exit 1
  fi
fi

if [[ ! -f "data/personas.parquet" || ! -f "data/persona_codes.schema.json" ]]; then
  echo "Die gebündelten Persona-Daten fehlen im Ordner data."
  read "?Drücke Enter zum Schließen ..."
  exit 1
fi

"$APP_PYTHON" app_server.py &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null || true' EXIT INT TERM

for attempt in {1..60}; do
  if /usr/bin/curl --silent --fail http://127.0.0.1:8765/api/status >/dev/null 2>&1; then
    /usr/bin/open http://127.0.0.1:8765
    break
  fi
  sleep 0.25
done

echo "MatrAIx Social Lab läuft unter http://127.0.0.1:8765"
echo "Dieses Fenster offen lassen. Mit Ctrl+C wird die App beendet."
wait "$SERVER_PID"
