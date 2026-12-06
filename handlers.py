import asyncio
import html
import random
import re
from typing import Optional

import telegram
from telegram import BotCommand, InputMediaPhoto, InputMediaVideo, Update
from telegram.ext import Application, ContextTypes

from api import (
    Collection,
    FileTooLargeError,
    Image,
    InstagramApiClient,
    TikTokApiClient,
    Video,
    VideoCollection,
    XApiClient,
    YouTubeApiClient,
)
from logger import logger

tiktok_api_client = TikTokApiClient()
youtube_api_client = YouTubeApiClient()
instagram_api_client = InstagramApiClient()
x_api_client = XApiClient()

TELEGRAM_MAX_IMG_SIZE = 10 * 1024 * 1024
TELEGRAM_MAX_VIDEO_SIZE = 50 * 1024 * 1024
TELEGRAM_MAX_CAPTION_LENGTH = 1024

TIKTOK_LINK_RE = re.compile(r"https?://(www\.)?(tiktok\.com|vm\.tiktok\.com|vt\.tiktok\.com)/.+")
YOUTUBE_SHORTS_LINK_RE = re.compile(r"https?://(www\.)?youtube\.com/shorts/.+|https?://youtu\.be/.+")
INSTAGRAM_REELS_LINK_RE = re.compile(r"https?://(www\.)?instagram\.com/(reels?|p)/.+")
X_LINK_RE = re.compile(r"https?://(?:www\.|mobile\.)?(?:x\.com|twitter\.com)/(?:[^/\s]+/)+status/\d+(?:[/?#]\S*)?$")


def is_tiktok_link(text: str) -> bool:
    return bool(TIKTOK_LINK_RE.match(text))


def is_youtube_shorts_link(text: str) -> bool:
    return bool(YOUTUBE_SHORTS_LINK_RE.match(text))


def is_instagram_reels_link(text: str) -> bool:
    return bool(INSTAGRAM_REELS_LINK_RE.match(text))


def is_x_link(text: str) -> bool:
    return bool(X_LINK_RE.match(text))


def _utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _truncate_utf16(text: str, max_len: int) -> str:
    if max_len <= 0:
        return ""
    if _utf16_len(text) <= max_len:
        return text
    if max_len == 1:
        return "…"

    target = max_len - 1
    current_len = 0
    chars: list[str] = []
    for ch in text:
        ch_len = _utf16_len(ch)
        if current_len + ch_len > target:
            break
        chars.append(ch)
        current_len += ch_len
    return "".join(chars).rstrip() + "…"


def build_caption(user: telegram.User, url: str, text: Optional[str] = None) -> str:
    raw_user_name = user.username or user.first_name
    user_name = html.escape(raw_user_name)
    user_link = f'<a href="tg://user?id={user.id}">{user_name}</a>'
    original_link = f'<a href="{html.escape(url, quote=True)}">оригинал</a>'
    footer = f"От {user_link} - {original_link}"

    cleaned_text = text.strip() if text else ""
    if not cleaned_text:
        return footer

    separator = "\n\n"
    footer_plain_len = _utf16_len(f"От {raw_user_name} - оригинал")
    max_text_len = TELEGRAM_MAX_CAPTION_LENGTH - footer_plain_len - _utf16_len(separator)
    truncated_text = _truncate_utf16(cleaned_text, max_text_len)
    if not truncated_text:
        return footer

    return f"<blockquote>{html.escape(truncated_text)}</blockquote>{separator}{footer}"


async def send_too_large_message(context: ContextTypes.DEFAULT_TYPE, chat_id: int, url: str) -> None:
    await context.bot.send_message(
        chat_id=chat_id,
        text=f"Видео слишком большое. <a href=\"{html.escape(url, quote=True)}\">Оригинал</a>.",
        parse_mode=telegram.constants.ParseMode.HTML,
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message or not message.text:
        return

    url = message.text.strip()
    if not (
        is_tiktok_link(url)
        or is_youtube_shorts_link(url)
        or is_instagram_reels_link(url)
        or is_x_link(url)
    ):
        return

    chat_id = message.chat_id
    caption = build_caption(message.from_user, url)

    try:
        await message.delete()
    except Exception as e:
        logger.warning(f"Failed to delete message: {e}")

    try:
        if is_tiktok_link(url):
            content = await asyncio.to_thread(tiktok_api_client.get_content, url, TELEGRAM_MAX_VIDEO_SIZE)
        elif is_youtube_shorts_link(url):
            content = await asyncio.to_thread(youtube_api_client.get_content, url, TELEGRAM_MAX_VIDEO_SIZE)
        elif is_instagram_reels_link(url):
            content = await asyncio.to_thread(instagram_api_client.get_content, url, TELEGRAM_MAX_VIDEO_SIZE)
        elif is_x_link(url):
            content = await asyncio.to_thread(x_api_client.get_content, url, TELEGRAM_MAX_VIDEO_SIZE)
        else:
            return

        if isinstance(content, Collection):
            with content as collection:
                media_group = []
                for image in collection.images[:10]:
                    if not image.temp or image.temp.size > TELEGRAM_MAX_IMG_SIZE:
                        continue

                    with open(image.temp.path, "rb") as image_file:
                        media_group.append(InputMediaPhoto(media=image_file.read()))

                if not media_group:
                    raise Exception("No images to send")

                media_group[0].caption = caption
                media_group[0].parse_mode = telegram.constants.ParseMode.HTML
                await context.bot.send_media_group(chat_id=chat_id, media=media_group)
                logger.info("Images sent successfully as media group")

                if collection.audio and collection.audio.temp:
                    with open(collection.audio.temp.path, "rb") as audio_file:
                        audio_data = audio_file.read()

                    await context.bot.send_audio(
                        chat_id=chat_id,
                        audio=audio_data,
                        title=collection.audio.title,
                        caption=caption,
                        parse_mode=telegram.constants.ParseMode.HTML,
                    )
                    logger.info("Audio sent successfully")

            return

        if isinstance(content, Image):
            with content as image:
                if not image.temp:
                    raise Exception("No image to send")

                if image.temp.size > TELEGRAM_MAX_IMG_SIZE:
                    raise FileTooLargeError(image.temp.size, TELEGRAM_MAX_IMG_SIZE)

                with open(image.temp.path, "rb") as image_file:
                    image_data = image_file.read()

                await context.bot.send_photo(
                    chat_id=chat_id,
                    photo=image_data,
                    caption=caption,
                    parse_mode=telegram.constants.ParseMode.HTML,
                )
                logger.info("Image sent successfully")
            return

        if isinstance(content, VideoCollection):
            with content as video_collection:
                media_group = []
                for video in video_collection.videos[:10]:
                    if not video.temp or video.temp.size > TELEGRAM_MAX_VIDEO_SIZE:
                        continue

                    with open(video.temp.path, "rb") as video_file:
                        media_group.append(
                            InputMediaVideo(
                                media=video_file.read(),
                                supports_streaming=True,
                                width=video.width,
                                height=video.height,
                                duration=video.duration,
                            )
                        )

                if not media_group:
                    raise Exception("No videos to send")

                media_group[0].caption = build_caption(message.from_user, url, video_collection.caption)
                media_group[0].parse_mode = telegram.constants.ParseMode.HTML
                await context.bot.send_media_group(chat_id=chat_id, media=media_group)
                logger.info("Videos sent successfully as media group")
            return

        if isinstance(content, Video):
            with content as video:
                if not video.temp:
                    raise Exception("No video to send")

                if video.temp.size > TELEGRAM_MAX_VIDEO_SIZE:
                    await send_too_large_message(context, chat_id, url)
                    return

                with open(video.temp.path, "rb") as video_file:
                    video_data = video_file.read()

                await context.bot.send_video(
                    chat_id=chat_id,
                    video=video_data,
                    supports_streaming=True,
                    caption=build_caption(message.from_user, url, video.caption),
                    parse_mode=telegram.constants.ParseMode.HTML,
                    width=video.width,
                    height=video.height,
                    duration=video.duration,
                )
                logger.info("Video sent successfully")
            return

        raise Exception("Unsupported content type")

    except FileTooLargeError as e:
        logger.info(f"Video is too large to send: size={e.size}, limit={e.limit}, url={url}")
        await send_too_large_message(context, chat_id, url)
    except Exception as e:
        logger.error(f"Error sending content: {e}")
        await context.bot.send_message(
            chat_id=chat_id,
            text=f"Что-то пошло не так. <a href=\"{html.escape(url, quote=True)}\">Оригинал</a>.",
            parse_mode=telegram.constants.ParseMode.HTML,
        )


async def roll(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message:
        return

    min_value = 100_000
    max_value = 1_000_000 - 1

    try:
        if len(context.args) == 1:
            min_value = 1
            max_value = int(context.args[0])
        elif len(context.args) == 2:
            min_value = int(context.args[0])
            max_value = int(context.args[1])

        await message.reply_text(str(random.randint(min_value, max_value)))
    except ValueError:
        await context.bot.send_message(chat_id=message.chat_id, text="Хочу чиселки!")
    except Exception as e:
        logger.error(f"Error rolling: {e}")
        await context.bot.send_message(
            chat_id=message.chat_id,
            text="Что-то пошло не так. Попробуйте позже.",
        )


async def choose(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message:
        return

    if len(context.args) <= 1:
        await context.bot.send_message(chat_id=message.chat_id, text="А где выбор?")
        return

    await context.bot.send_message(chat_id=message.chat_id, text=random.choice(context.args))


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message:
        return

    help_text = (
        "<b>Доступные команды:</b>\n\n"
        "🎲 <code>/roll [max]</code> или <code>/roll [min] [max]</code>\n"
        "Случайное число от 1 до 1,000,000 по умолчанию\n\n"
        "🤔 <code>/ch option1 option2 ...</code>\n"
        "Выбрать одну опцию из предложенных\n\n"
        "💬 <code>/help</code>\n"
        "Показать это сообщение\n\n"
        "📹 <b>Автоматическая обработка:</b>\n"
        "Отправь ссылку на TikTok, YouTube Shorts, Instagram Reels или X (Twitter)"
    )

    await context.bot.send_message(
        chat_id=message.chat_id,
        text=help_text,
        parse_mode=telegram.constants.ParseMode.HTML,
    )


async def set_commands(app: Application) -> None:
    commands = [
        BotCommand("roll", "Случайное число"),
        BotCommand("ch", "Выбрать из опций"),
        BotCommand("help", "Справка по командам"),
    ]
    await app.bot.set_my_commands(commands)
