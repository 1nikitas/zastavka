#!/bin/bash
# Установка движка стилей: открытый проект cpp-3d-styles (MIT), закреплённая версия.
set -eu
cd "$(dirname "$0")"
COMMIT=839fc73
for tool in git python3 clang++ ffmpeg ffprobe; do
  command -v "$tool" >/dev/null || { echo "Не найден $tool. Установите его и запустите ./setup.sh ещё раз." >&2; exit 1; }
done
python3 -c "import numpy, PIL" 2>/dev/null || { echo "Нужны пакеты Python: pip install -r requirements.txt" >&2; exit 1; }
if [ ! -e engine/styles.py ]; then
  git clone https://github.com/petergpt/cpp-3d-styles engine
  git -C engine checkout --quiet "$COMMIT"
fi
echo "Движок стилей готов: $(git -C engine rev-parse --short HEAD)"
if [ "${1:-}" = "--atlas" ] && [ ! -d atlas ]; then
  # Полный каталог стилей с роликами из официального релиза cpp-3d-styles (MIT), около 1 ГБ.
  command -v unzip >/dev/null || { echo "Не найден unzip." >&2; exit 1; }
  mkdir atlas
  curl -L --fail --progress-bar -o atlas/release.zip \
    https://github.com/petergpt/cpp-3d-styles/releases/download/v1.0.0/cpp-3d-styles.zip
  unzip -q atlas/release.zip -d atlas && rm atlas/release.zip
  echo "Каталог стилей установлен в папку atlas/"
fi
echo "Проверка: python3 zastavka.py make briefs/demo-day.json --quality draft --out packs/demo-day-draft"
echo "Интерфейс: python3 zastavka.py ui   (полный каталог стилей: ./setup.sh --atlas, около 1 ГБ)"
