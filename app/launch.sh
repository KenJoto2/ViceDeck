#!/usr/bin/env sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

VD_PORT="18420"
VD_DEV=""
VD_BROWSER=""
VD_INSTALL_EXTRAS="0"
VD_CHECK="0"

show_help() {
    cat <<'EOF'

ViceDeck - Cross-Platform Standalone PC Edition Manager

Usage:
  ./app/launch.sh [options]

Options:
  --port <N>          Listen port (default: 18420)
  --browser           Open directly in default browser with mini host controller
  --dev               Start live-reloading backend + desktop window
  --install-extras    Install optional pywebview embedded desktop window via pip
  --check             Verify window host dependencies and exit
  --help, -h          Show this help message

EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --help|-h)
            show_help
            exit 0
            ;;
        --dev)
            VD_DEV="1"
            shift
            ;;
        --browser)
            VD_BROWSER="--browser"
            shift
            ;;
        --install-extras)
            VD_INSTALL_EXTRAS="1"
            shift
            ;;
        --check)
            VD_CHECK="1"
            shift
            ;;
        --port)
            if [ "$#" -lt 2 ] || [ -z "$2" ]; then
                printf '%s\n' "[ViceDeck] --port requires a numeric port argument." >&2
                exit 1
            fi
            VD_PORT="$2"
            shift 2
            ;;
        --port=*)
            VD_PORT="${1#--port=}"
            shift
            ;;
        *)
            printf '%s\n' "[ViceDeck] Ignoring unknown option: $1" >&2
            shift
            ;;
    esac
done

case "$VD_PORT" in
    ''|*[!0-9]*)
        printf '%s\n' "[ViceDeck] Invalid --port value '$VD_PORT'. Use a number between 1 and 65535, e.g. --port 18420." >&2
        exit 1
        ;;
esac
if [ "$VD_PORT" -lt 1 ] || [ "$VD_PORT" -gt 65535 ]; then
    printf '%s\n' "[ViceDeck] Invalid --port value '$VD_PORT'. Use a number between 1 and 65535." >&2
    exit 1
fi

if [ ! -f "$ROOT_DIR/app/server.py" ] || [ ! -f "$ROOT_DIR/app/vicedeck_window.py" ]; then
    printf '%s\n' "[ViceDeck] Missing app/server.py or app/vicedeck_window.py in $ROOT_DIR." >&2
    printf '%s\n' "[ViceDeck] Run from the full ViceDeck repository or extracted release directory." >&2
    exit 1
fi

PY_CMD=""
for candidate in python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        if "$candidate" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; then
            PY_CMD="$candidate"
            break
        fi
    fi
done

if [ -z "$PY_CMD" ]; then
    printf '%s\n' "[ViceDeck] Python 3.10+ was not found on PATH." >&2
    printf '%s\n' "[ViceDeck] Install Python 3.10+ via your OS package manager (e.g. apt/dnf/brew) or https://www.python.org/downloads/." >&2
    exit 1
fi

cd "$ROOT_DIR"

mkdir -p \
    "$ROOT_DIR/workspace/mods/overlay" \
    "$ROOT_DIR/workspace/data/overlay" \
    "$ROOT_DIR/workspace/saves" \
    "$ROOT_DIR/workspace/cache"

if [ "$VD_INSTALL_EXTRAS" = "1" ]; then
    printf '%s\n' "[ViceDeck] Installing optional pywebview embedded window package..."
    "$PY_CMD" -m pip install -r "$ROOT_DIR/app/requirements.txt"
fi

if [ "$VD_CHECK" = "1" ]; then
    exec "$PY_CMD" "$ROOT_DIR/app/vicedeck_window.py" --check
fi

if ! "$PY_CMD" -c "import webview" >/dev/null 2>&1; then
    if "$PY_CMD" -c "import tkinter" >/dev/null 2>&1; then
        printf '%s\n' "[ViceDeck] Optional pywebview not installed; falling back to tkinter/browser host mode."
    else
        printf '%s\n' "[ViceDeck] Neither pywebview nor tkinter detected; install python3-tk or pip install pywebview if no window opens." >&2
    fi
fi

printf '%s\n' "[ViceDeck] Starting ViceDeck on http://127.0.0.1:$VD_PORT/ ..."
if [ "$VD_DEV" = "1" ]; then
    printf '%s\n' "[ViceDeck] Dev live-reload mode enabled."
    exec "$PY_CMD" "$ROOT_DIR/app/dev.py" --port "$VD_PORT"
fi

if [ -n "$VD_BROWSER" ]; then
    exec "$PY_CMD" "$ROOT_DIR/app/vicedeck_window.py" --port "$VD_PORT" --browser
fi

exec "$PY_CMD" "$ROOT_DIR/app/vicedeck_window.py" --port "$VD_PORT"
