#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Запуск аннотатора. Первый раз создаёт окружение автоматически (~5 мин).
#
#   ./start.sh person1
#   ./start.sh person2
#   ./start.sh person1 --start 5    # начать с 5-го изображения
# ---------------------------------------------------------------------------
set -euo pipefail

PERSON="${1:-}"
if [[ -z "$PERSON" ]]; then
    echo "Использование:"
    echo "  ./start.sh person1"
    echo "  ./start.sh person2"
    exit 1
fi

# ── Найти conda ────────────────────────────────────────────────────────────
find_conda() {
    for candidate in \
        "$HOME/miniconda3/bin/conda" \
        "$HOME/anaconda3/bin/conda" \
        "$HOME/miniforge3/bin/conda" \
        "/opt/homebrew/Caskroom/miniconda/base/bin/conda" \
        "/usr/local/bin/conda" \
        "$(command -v conda 2>/dev/null || true)"
    do
        [[ -x "$candidate" ]] && echo "$candidate" && return
    done
    echo ""
}

CONDA_BIN="$(find_conda)"
if [[ -z "$CONDA_BIN" ]]; then
    echo "❌ conda не найдена. Установи Miniconda:"
    echo "   https://docs.conda.io/en/latest/miniconda.html"
    exit 1
fi

# ── Создать окружение, если его нет ────────────────────────────────────────
ENV_NAME="annotation"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! "$CONDA_BIN" env list | grep -qE "^${ENV_NAME}\s"; then
    echo "⏳ Первый запуск: создаю окружение '${ENV_NAME}' (~5 мин)..."
    "$CONDA_BIN" env create -f "$SCRIPT_DIR/environment.yml"
    echo "✅ Окружение создано."
fi

# ── Запустить аннотатор ────────────────────────────────────────────────────
echo "🔬 Запускаю аннотатор для ${PERSON}..."
"$CONDA_BIN" run -n "$ENV_NAME" --no-capture-output \
    python "$SCRIPT_DIR/annotate.py" "$@"
