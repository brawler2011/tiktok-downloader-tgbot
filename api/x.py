import os
import re
import tempfile
from typing import Any, Optional

import requests

from api.errors import FileTooLargeError
from api.http_client import DEFAULT_HEADERS, REQUEST_TIMEOUT, save_media_to_tmp
from api.models import Image, TempFile, Video, VideoCollection
from api.translator import ensure_ru_or_en_caption
from api.x_card import extract_tweet_text, render_x_post_card
from api.yt_dlp_client import download_video

X_STATUS_ID_RE = re.compile(r"(?:x|twitter)\.com/(?:[^/\s]+/)+status/(\d+)")
FXTWITTER_API_TEMPLATE = "https://api.fxtwitter.com/i/status/{status_id}"


def _extract_status_id(post_url: str) -> str:
    match = X_STATUS_ID_RE.search(post_url)
    if not match:
        raise ValueError("Invalid X/Twitter status URL")
    return match.group(1)


def _fetch_tweet_data(status_id: str) -> dict[str, Any]:
    api_url = FXTWITTER_API_TEMPLATE.format(status_id=status_id)
    response = requests.get(api_url, headers=DEFAULT_HEADERS, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    payload = response.json()

    if not isinstance(payload, dict) or payload.get("code") != 200:
        message = payload.get("message") if isinstance(payload, dict) else "FxTwitter API error"
        raise RuntimeError(f"Failed to fetch X post: {message}")

    tweet = payload.get("tweet")
    if not isinstance(tweet, dict):
        raise RuntimeError("FxTwitter API response missing tweet payload")

    return tweet


def _select_video_candidates(video_info: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    formats = video_info.get("formats")
    if isinstance(formats, list):
        mp4_formats = [
            fmt
            for fmt in formats
            if isinstance(fmt, dict)
            and isinstance(fmt.get("url"), str)
            and (fmt.get("container") == "mp4" or ".mp4" in fmt["url"])
            and ".m3u8" not in fmt["url"]
        ]
        # Prefer H.264 for Telegram mobile compatibility, then highest bitrate.
        mp4_formats.sort(
            key=lambda fmt: (
                1 if fmt.get("codec") == "h264" else 0,
                fmt.get("bitrate") or 0,
                (fmt.get("width") or 0) * (fmt.get("height") or 0),
            ),
            reverse=True,
        )
        for fmt in mp4_formats:
            url = fmt["url"]
            if url not in seen_urls:
                seen_urls.add(url)
                candidates.append(
                    {
                        "url": url,
                        "size": fmt.get("size"),
                        "width": fmt.get("width") or video_info.get("width"),
                        "height": fmt.get("height") or video_info.get("height"),
                    }
                )

    primary_url = video_info.get("url")
    if isinstance(primary_url, str) and ".m3u8" not in primary_url and primary_url not in seen_urls:
        candidates.append(
            {
                "url": primary_url,
                "size": video_info.get("filesize"),
                "width": video_info.get("width"),
                "height": video_info.get("height"),
            }
        )

    return candidates


def _download_single_fx_video(
    video_info: dict[str, Any],
    max_video_size: Optional[int],
) -> Video:
    candidates = _select_video_candidates(video_info)
    if not candidates:
        raise RuntimeError("No downloadable MP4 candidate found for X video")

    raw_duration = video_info.get("duration")
    duration = int(round(raw_duration)) if isinstance(raw_duration, (int, float)) and raw_duration > 0 else None

    too_large_error: Optional[FileTooLargeError] = None
    last_error: Optional[Exception] = None

    for candidate in candidates:
        known_size = candidate.get("size")
        if max_video_size is not None and isinstance(known_size, int) and known_size > max_video_size:
            too_large_error = FileTooLargeError(known_size, max_video_size)
            continue

        try:
            temp = save_media_to_tmp(candidate["url"], ".mp4", max_size=max_video_size)
            return Video(
                url=candidate["url"],
                temp=temp,
                width=candidate.get("width"),
                height=candidate.get("height"),
                duration=duration,
            )
        except FileTooLargeError as exc:
            too_large_error = exc
        except Exception as exc:
            last_error = exc

    if too_large_error is not None:
        raise too_large_error
    if last_error is not None:
        raise last_error
    raise RuntimeError("Failed to download X video")


class XApiClient:
    """Downloads videos or renders 1:1 post card images for X (Twitter) status links."""

    def get_content(
        self,
        post_url: str,
        max_video_size: Optional[int] = None,
    ) -> Video | VideoCollection | Image:
        status_id = _extract_status_id(post_url)

        try:
            tweet = _fetch_tweet_data(status_id)
        except Exception as fx_exc:
            # Fall back to yt-dlp in case the post contains video and FxTwitter is temporarily unavailable.
            try:
                return download_video(post_url, max_video_size=max_video_size)
            except FileTooLargeError:
                raise
            except Exception:
                raise RuntimeError(f"Failed to fetch X post: {fx_exc}") from fx_exc

        media = tweet.get("media") if isinstance(tweet.get("media"), dict) else {}
        videos = media.get("videos") if isinstance(media.get("videos"), list) else []

        if videos:
            return self._get_videos(post_url, tweet, videos, max_video_size)

        return self._render_post_image(post_url, tweet)

    def _get_videos(
        self,
        post_url: str,
        tweet: dict[str, Any],
        videos: list[dict[str, Any]],
        max_video_size: Optional[int],
    ) -> Video | VideoCollection:
        raw_caption = extract_tweet_text(tweet)
        caption = ensure_ru_or_en_caption(raw_caption, source_lang=tweet.get("lang"))

        if len(videos) == 1:
            try:
                video = _download_single_fx_video(videos[0], max_video_size=max_video_size)
            except FileTooLargeError:
                raise
            except Exception:
                video = download_video(post_url, max_video_size=max_video_size)

            video.caption = caption
            return video

        downloaded: list[Video] = []
        try:
            for video_info in videos[:10]:
                downloaded.append(_download_single_fx_video(video_info, max_video_size=max_video_size))
            return VideoCollection(downloaded, caption=caption)
        except Exception:
            for item in downloaded:
                item.__exit__(None, None, None)
            raise

    def _render_post_image(self, post_url: str, tweet: dict[str, Any]) -> Image:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as temp_file:
            output_path = temp_file.name

        try:
            render_x_post_card(tweet, output_path)
            size = os.path.getsize(output_path)
            if size == 0:
                raise RuntimeError("Rendered X post card image is empty")
            return Image(url=post_url, temp=TempFile(size=size, path=output_path))
        except Exception:
            try:
                os.remove(output_path)
            except FileNotFoundError:
                pass
            raise
