#!/usr/bin/env python3
"""
Telegram бот для скачивания аудио с YouTube / VK Video.

Принцип работы:
1. Пользователь отправляет ссылку на видео
2. yt-dlp скачивает видео + извлекает аудио
3. Готовый аудиофайл сохраняется в AUDIO_OUTPUT_DIR
4. Бот присылает подтверждение с названием

Поддерживает cookies для обхода блокировок YouTube.
"""

import asyncio
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)

# ---------------------------------------------------------------------------
# Загрузка конфигурации
# ---------------------------------------------------------------------------

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
AUDIO_OUTPUT_DIR = Path(os.getenv("AUDIO_OUTPUT_DIR", "/var/audio-archive"))
ALLOWED_USERS_STR = os.getenv("ALLOWED_USERS", "")
ALLOWED_USERS = {int(uid.strip()) for uid in ALLOWED_USERS_STR.split(",") if uid.strip().isdigit()}
COOKIES_FILE = os.getenv("COOKIES_FILE", "")
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "500"))
AUDIO_FORMAT = os.getenv("AUDIO_FORMAT", "mp3")
AUDIO_QUALITY = os.getenv("AUDIO_QUALITY", "0")
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Валидация
# ---------------------------------------------------------------------------

SUPPORTED_DOMAINS = re.compile(
    r"(youtube\.com|youtu\.be|vkvideo\.ru|vk\.com/video|rutube\.ru)"
)


def _validate_token() -> None:
    if not BOT_TOKEN:
        msg = "❌ TELEGRAM_BOT_TOKEN не задан в .env"
        raise SystemExit(msg)


def _check_ffmpeg() -> None:
    if not shutil.which("ffmpeg"):
        logger.warning("⚠️  ffmpeg не найден — yt-dlp не сможет извлечь аудио")


def _ensure_output_dir() -> None:
    AUDIO_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    logger.info("📁 Папка для аудио: %s", AUDIO_OUTPUT_DIR.resolve())


# ---------------------------------------------------------------------------
# Проверка пользователя
# ---------------------------------------------------------------------------

def _is_allowed(user_id: int) -> bool:
    if not ALLOWED_USERS:
        return True  # если список пуст — открыто для всех
    return user_id in ALLOWED_USERS


# ---------------------------------------------------------------------------
# Размер будущего аудио (грубая оценка)
# ---------------------------------------------------------------------------

def _estimate_audio_size(duration_sec: int | None) -> int:
    """
    Примерная оценка размера MP3: ~1 MB / минуту при 128kbps.
    """
    if duration_sec is None:
        return 0
    return int(duration_sec * 128_000 / 8)  # бит → байты


# ---------------------------------------------------------------------------
# yt-dlp: скачивание + извлечение аудио
# ---------------------------------------------------------------------------

def _build_ydl_opts(output_dir: str) -> dict:
    """Собрать опции yt-dlp для конкретного видео."""
    opts: dict = {
        # Максимально отказоустойчивый формат:
        # 1. bestaudio (m4a) — лучший аудиопоток в AAC
        # 2. bestaudio (webm) — лучший аудиопоток в Opus
        # 3. bestaudio — любой аудиопоток
        # 4. best — любой комбинированный формат (видео+аудио)
        #    из него FFmpeg всё равно вытащит аудио
        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": AUDIO_FORMAT,
                "preferredquality": AUDIO_QUALITY,
            }
        ],
        "outtmpl": os.path.join(output_dir, "%(title).120s.%(ext)s"),
        "quiet": True,
        "no_warnings": False,
        "extract_flat": False,
        "ignoreerrors": False,
        "retries": 5,
        "fragment_retries": 5,
        # --- Cookies (для обхода блокировок YouTube) ---
        "cookiefile": COOKIES_FILE or None,
        # --- JS-решения (для YouTube с cookies) ---
        # Cookies заставляют YouTube проверять JS-вычисления.
        # Без этого deno не может решить challenge и форматы не видны.
        # ejs:github скачивает скрипт-решатель с GitHub.
        "remote_components": "ejs:github",
    }
    return opts


async def download_audio(url: str) -> tuple[str, str]:
    """
    Скачать видео по url, извлечь аудио.
    Возвращает (абсолютный_путь_к_аудиофайлу, название_видео).
    """
    tmpdir = tempfile.mkdtemp(prefix="ytbot_")
    try:
        opts = _build_ydl_opts(tmpdir)

        # yt-dlp блокирующий — запускаем в executor'е
        loop = asyncio.get_running_loop()

        def _run() -> tuple[str, str]:
            import yt_dlp

            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title: str = info.get("title", "Unknown") if info else "Unknown"

            # Найти скачанный файл
            found: str | None = None
            for f in os.listdir(tmpdir):
                if f.endswith(f".{AUDIO_FORMAT}"):
                    found = os.path.join(tmpdir, f)
                    break
            if not found:
                raise RuntimeError("Аудиофайл не создан после обработки")
            return found, title

        audio_path, title = await loop.run_in_executor(None, _run)

        # Перемещаем в целевую папку с уникальным именем
        ext = Path(audio_path).suffix
        safe_title = re.sub(r"[^\w\.\-\(\) ]", "_", title)[:100]
        timestamp = int(time.time())
        dest_name = f"{safe_title}_{timestamp}{ext}"
        dest_path = AUDIO_OUTPUT_DIR / dest_name

        # Если файл уже есть — добавляем суффикс
        counter = 1
        while dest_path.exists():
            stem = dest_path.stem.rstrip("_0123456789")
            dest_path = AUDIO_OUTPUT_DIR / f"{stem}_{counter}{ext}"
            counter += 1

        shutil.move(audio_path, str(dest_path))
        logger.info("✅ Сохранён: %s", dest_path)

        # Очистка временной папки
        shutil.rmtree(tmpdir, ignore_errors=True)

        return str(dest_path), title

    except Exception:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise


# ---------------------------------------------------------------------------
# Telegram handlers
# ---------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not _is_allowed(user.id if user else 0):
        await update.message.reply_text("⛔ Доступ запрещён.")
        return

    await update.message.reply_text(
        "🎵 <b>Audio Grabber Bot</b>\n\n"
        "Просто отправь ссылку на видео с YouTube / VK Video / RuTube / VK,\n"
        "и я пришлю тебе аудиофайл.\n\n"
        "Или отправь <b>аудиофайл</b> — я сохраню его в ту же папку.\n\n"
        "Поддерживаемые источники:\n"
        "• youtube.com / youtu.be\n"
        "• vkvideo.ru\n"
        "• vk.com/video\n"
        "• rutube.ru",
        parse_mode="HTML",
    )


async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    uid = user.id if user else 0

    if not _is_allowed(uid):
        await update.message.reply_text("⛔ Доступ запрещён.")
        return

    text = update.message.text or update.message.caption or ""
    text = text.strip()

    if not SUPPORTED_DOMAINS.search(text):
        await update.message.reply_text(
            "❌ Ссылка не поддерживается.\n"
            "Отправь ссылку с YouTube, VK Video, RuTube или VK."
        )
        return

    msg = await update.message.reply_text("⏳ Получаю информацию о видео...")

    try:
        # Получаем метаданные для проверки размера
        import yt_dlp

        def _get_info() -> dict | None:
            extra_opts = {"quiet": True, "no_warnings": False}
            if COOKIES_FILE:
                extra_opts["cookiefile"] = COOKIES_FILE
            with yt_dlp.YoutubeDL(extra_opts) as ydl:
                return ydl.extract_info(text, download=False)

        loop = asyncio.get_running_loop()
        info = await loop.run_in_executor(None, _get_info)

        if not info:
            await msg.edit_text("❌ Не удалось получить информацию о видео.")
            return

        title = info.get("title", "Unknown")
        duration = info.get("duration")
        estimated = _estimate_audio_size(duration)

        if estimated > MAX_FILE_SIZE_BYTES:
            await msg.edit_text(
                f"❌ Видео слишком большое (> {MAX_FILE_SIZE_MB} MB).\n"
                f"Название: {title}\n"
                f"Длительность: {duration // 60}:{duration % 60:02d} мин"
            )
            return

        await msg.edit_text(
            f"📥 <b>{title}</b>\n"
            f"⏱ Длительность: {duration // 60}:{duration % 60:02d} мин\n"
            f"⬇ Скачиваю и извлекаю аудио…",
            parse_mode="HTML",
        )

        audio_path, audio_title = await download_audio(text)

        await msg.edit_text(
            f"✅ Готово!\n"
            f"🎵 <b>{audio_title}</b>\n"
            f"📁 {Path(audio_path).name}\n"
            f"💾 {Path(audio_path).stat().st_size // 1024 // 1024} MB",
            parse_mode="HTML",
        )

    except Exception as exc:
        logger.exception("Ошибка обработки")
        err_msg = str(exc)[:500]
        await msg.edit_text(f"❌ Ошибка: {err_msg}")


async def handle_audio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Сохранить присланный аудиофайл в AUDIO_OUTPUT_DIR."""
    user = update.effective_user
    uid = user.id if user else 0

    if not _is_allowed(uid):
        await update.message.reply_text("⛔ Доступ запрещён.")
        return

    audio = update.message.audio
    msg = await update.message.reply_text("⏳ Скачиваю аудиофайл...")

    try:
        # Определяем имя файла
        if audio.file_name:
            # Убираем путь, оставляем только имя
            original_name = Path(audio.file_name).name
        elif audio.title:
            safe = re.sub(r"[^\w\.\-\(\) ]", "_", audio.title)[:80]
            original_name = f"{safe}.{audio.mime_type.split('/')[-1] if audio.mime_type else 'mp3'}"
        else:
            original_name = f"audio_{int(time.time())}.mp3"

        # Если файл уже есть — добавляем суффикс
        dest_path = AUDIO_OUTPUT_DIR / original_name
        counter = 1
        while dest_path.exists():
            stem = dest_path.stem.rstrip("_0123456789")
            ext = dest_path.suffix
            dest_path = AUDIO_OUTPUT_DIR / f"{stem}_{counter}{ext}"
            counter += 1

        # Скачиваем из Telegram
        file = await context.bot.get_file(audio.file_id)
        await file.download_to_drive(custom_path=str(dest_path))

        size_mb = dest_path.stat().st_size // 1024 // 1024
        await msg.edit_text(
            f"✅ Аудио сохранено!\n"
            f"🎵 <b>{dest_path.name}</b>\n"
            f"💾 {size_mb} MB\n"
            f"📁 {dest_path.parent}",
            parse_mode="HTML",
        )
        logger.info("✅ Сохранён аудиофайл из Telegram: %s", dest_path)

    except Exception as exc:
        logger.exception("Ошибка при сохранении аудио из Telegram")
        await msg.edit_text(f"❌ Ошибка: {str(exc)[:500]}")


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "🔹 Просто отправь ссылку на видео.\n"
        "🔹 Поддерживаются: YouTube, VK Video, RuTube, VK.\n"
        "🔹 Файлы сохраняются в аудиоархив на сервере.\n"
        "🔹 Максимальный размер: {} MB.".format(MAX_FILE_SIZE_MB)
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    _validate_token()
    _check_ffmpeg()
    _ensure_output_dir()

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_link))
    app.add_handler(MessageHandler(filters.AUDIO, handle_audio))

    logger.info("🚀 Бот запущен и слушает сообщения...")
    app.run_polling()


if __name__ == "__main__":
    main()