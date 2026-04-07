#!/usr/bin/env bash
# Закоммитить и отправить разметку на GitHub.
#
#   ./submit.sh person1
#   ./submit.sh person2
# ---------------------------------------------------------------------------
set -euo pipefail

PERSON="${1:-}"
if [[ -z "$PERSON" ]]; then
    echo "Использование: ./submit.sh person1   (или person2)"
    exit 1
fi

LABELS_DIR="$PERSON/labels"

if [[ ! -d "$LABELS_DIR" ]]; then
    echo "❌ Папка $LABELS_DIR не найдена. Запусти сначала аннотатор."
    exit 1
fi

COUNT=$(find "$LABELS_DIR" -name "nuclei.tif" | wc -l | tr -d ' ')
if [[ "$COUNT" -eq 0 ]]; then
    echo "⚠️  В $LABELS_DIR пока нет сохранённых разметок."
    exit 1
fi

echo "📦 Добавляю $COUNT размеченных кадров из $LABELS_DIR..."
git add "$LABELS_DIR"

TIMESTAMP=$(date "+%Y-%m-%d %H:%M")
git commit -m "annotation: $PERSON — $COUNT frames ($TIMESTAMP)" || {
    echo "ℹ️  Нечего коммитить (разметка не изменилась)."
    exit 0
}

echo "🚀 Отправляю на GitHub..."
git push

echo "✅ Готово! $COUNT кадров отправлено."
