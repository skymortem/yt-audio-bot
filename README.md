# 🎵 YT Audio Grabber Bot

Telegram-бот для скачивания аудио из YouTube / VK Video / RuTube.

## Возможности

- ✅ Скачивает видео с YouTube, VK Video, RuTube, VK
- ✅ Извлекает аудио (MP3 по умолчанию)
- ✅ Сохраняет в `/var/audio-archive/` на сервере
- ✅ Поддержка cookies для обхода блокировок YouTube
- ✅ Ограничение по размеру файла
- ✅ Белый список пользователей
- ✅ Systemd для автозапуска

## Быстрый старт

### 1. Клонировать и настроить

```bash
git clone ... /opt/yt-audio-bot
cd /opt/yt-audio-bot

# Создать .env
cp .env.example .env
nano .env
```

В `.env` нужно указать:

| Параметр | Описание | Пример |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Токен от @BotFather | `123456:ABC-DEF...` |
| `AUDIO_OUTPUT_DIR` | Куда сохранять аудио | `/var/audio-archive` |
| `ALLOWED_USERS` | ID пользователей (через запятую) | `123456,789012` |
| `COOKIES_FILE` | Путь к cookies.txt | `/etc/yt-audio-bot/cookies.txt` |

### 2. Установить зависимости

```bash
# Системные
apt install -y python3 python3-venv python3-pip ffmpeg curl

# Deno — JS-рантайм для yt-dlp (нужен для cookies YouTube)
curl -fsSL https://deno.land/install.sh | sh -s -- -y
export DENO_INSTALL="$HOME/.deno"
export PATH="$DENO_INSTALL/bin:$PATH"

# Python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Запустить

```bash
# Ручной запуск (для теста)
source .venv/bin/activate
python3 main.py

# Через systemd (постоянная работа)
cp yt-audio-bot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now yt-audio-bot
journalctl -u yt-audio-bot -f
```

### 4. Или запустить установочный скрипт

```bash
chmod +x install.sh
sudo ./install.sh
```

## 🍪 Cookies для YouTube

Чтобы YouTube не банил бота, нужно передать куки от авторизованного браузера.

### Способ 1: Экспорт cookies.txt (рекомендуется)

1. Установите расширение [Get cookies.txt LOCALLY](https://chrome.google.com/webstore/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc) для Chrome/Edge или [cookies.txt](https://addons.mozilla.org/ru/firefox/addon/cookies-txt/) для Firefox
2. Зайдите на youtube.com, авторизуйтесь
3. Нажмите на расширение → **Export** → сохраните файл
4. Загрузите на сервер:
   ```bash
   scp ~/Downloads/cookies.txt root@YOUR_SERVER:/etc/yt-audio-bot/cookies.txt
   ```
5. Укажите путь в `.env`:
   ```
   COOKIES_FILE=/etc/yt-audio-bot/cookies.txt
   ```
6. Перезапустите бота: `systemctl restart yt-audio-bot`

> **Важно:** yt-dlp с cookies использует JS-решения YouTube.
> На сервере должен быть установлен **deno** и в коде включён
> `remote_components: "ejs:github"` (уже есть в main.py).
> Без этого cookies будут вызывать ошибку *«Requested format is not available»*.

### Способ 2: Куки из Firefox напрямую

Если Firefox стоит на сервере (или вы используете X сервер):

```bash
# Установить Firefox (если нет)
apt install firefox

# yt-dlp умеет читать куки из браузера напрямую:
yt-dlp --cookies-from-browser firefox <URL>
```

Для этого способа нужно зайти в Firefox под своей учёткой и авторизоваться на YouTube.

### Как обновлять cookies

YouTube-куки живут около 1-2 месяцев. Настройте cron для автообновления:

```bash
# Создать скрипт обновления
cat > /opt/yt-audio-bot/refresh_cookies.sh << 'EOF'
#!/bin/bash
# Используем yt-dlp --cookies-from-browser для обновления
# (если браузер доступен) или просто напоминание
echo "Напомни обновить cookies.txt на сервере!"
EOF

chmod +x /opt/yt-audio-bot/refresh_cookies.sh
```

## 🔧 Команды бота

- `/start` — приветствие и инструкция
- `/help` — справка
- Просто отправь ссылку — бот скачает и извлечёт аудио

## 📁 Структура проекта

```
/opt/yt-audio-bot/
├── main.py              # Основной код бота
├── requirements.txt     # Python зависимости
├── .env                 # Конфигурация (токен, пути)
├── .venv/               # Виртуальное окружение
└── yt-audio-bot.service # Systemd unit

/var/audio-archive/      # Сохранённые аудиофайлы
/etc/yt-audio-bot/       # Конфигурация (cookies.txt)
```

## Логи

```bash
# Режим реального времени
journalctl -u yt-audio-bot -f

# Последние 50 строк
journalctl -u yt-audio-bot -n 50 --no-pager
```

## 🐳 Docker (альтернатива)

Бот также может работать в Docker:

```dockerfile
FROM python:3.11-slim
RUN apt-get update && apt-get install -y ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["python3", "main.py"]
```