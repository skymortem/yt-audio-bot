#!/usr/bin/env bash
set -euo pipefail

# =========================================================================
# Установка Telegram бота для скачивания аудио с YouTube / VK Video
# Запускать на Ubuntu 22.04 / 24.04 от root или с sudo
# =========================================================================

REPO_DIR="/opt/yt-audio-bot"
SERVICE_NAME="yt-audio-bot"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

echo "=========================================="
echo " Установка YT Audio Grabber Bot"
echo "=========================================="

# --- 1. Системные зависимости + Deno ---
echo "➡  Устанавливаю пакеты и Deno (JS-рантайм для yt-dlp)..."
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip ffmpeg curl
# Deno — нужен для решения JS-задач YouTube при использовании cookies
export DENO_INSTALL="/root/.deno"
curl -fsSL https://deno.land/install.sh | sh -s -- -y
export PATH="$DENO_INSTALL/bin:$PATH"

# --- 2. Копируем файлы бота ---
echo "➡  Копирую проект в ${REPO_DIR}..."
mkdir -p "${REPO_DIR}"
# Предполагаем, что скрипт запускается из папки с проектом,
# либо файлы уже скопированы вручную
if [ -f "./main.py" ]; then
    cp -r ./*.py ./*.txt ./.env.example "${REPO_DIR}/"
else
    echo "⚠️  main.py не найден — скопируйте файлы в ${REPO_DIR} вручную"
fi

# --- 3. Виртуальное окружение ---
echo "➡  Создаю виртуальное окружение..."
python3 -m venv "${REPO_DIR}/.venv"
source "${REPO_DIR}/.venv/bin/activate"
pip install --quiet --upgrade pip
pip install --quiet -r "${REPO_DIR}/requirements.txt"

# --- 4. Папка для аудио ---
echo "➡  Создаю папку для аудиофайлов..."
mkdir -p /var/audio-archive
chmod 755 /var/audio-archive

# --- 5. Папка для cookies ---
echo "➡  Создаю папку для конфига..."
mkdir -p /etc/yt-audio-bot

# --- 6. Копируем .env.example → .env (если нет) ---
if [ ! -f "${REPO_DIR}/.env" ]; then
    cp "${REPO_DIR}/.env.example" "${REPO_DIR}/.env"
    echo "⚠️  Создан ${REPO_DIR}/.env — отредактируйте токен!"
fi

# --- 7. Systemd сервис ---
echo "➡  Устанавливаю systemd unit..."
if [ -f "./yt-audio-bot.service" ]; then
    cp "./yt-audio-bot.service" "${SERVICE_FILE}"
elif [ -f "${REPO_DIR}/yt-audio-bot.service" ]; then
    cp "${REPO_DIR}/yt-audio-bot.service" "${SERVICE_FILE}"
fi

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}"

echo ""
echo "=========================================="
echo " ✅ Установка завершена!"
echo "=========================================="
echo ""
echo "1. Отредактируйте токен:"
echo "   nano ${REPO_DIR}/.env"
echo ""
echo "2. (Опционально) Положите cookies.txt:"
echo "   Экспорт из браузера → /etc/yt-audio-bot/cookies.txt"
echo ""
echo "3. Запустите бота:"
echo "   systemctl start ${SERVICE_NAME}"
echo ""
echo "4. Логи:"
echo "   journalctl -u ${SERVICE_NAME} -f"
echo "=========================================="