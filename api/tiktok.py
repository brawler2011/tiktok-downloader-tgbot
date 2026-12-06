from typing import Optional

import requests

from api.http_client import DEFAULT_HEADERS, REQUEST_TIMEOUT, save_media_to_tmp
from api.models import Audio, Collection, Image, Video


class TikTokApiClient:
    def __init__(self):
        self.api_url = "https://tikwm.com/api/"

    def get_content(self, tiktok_url: str, max_video_size: Optional[int] = None) -> Collection | Video:
        params = {"url": tiktok_url}

        response = requests.get(self.api_url, params=params, headers=DEFAULT_HEADERS, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        body = response.json()

        if body.get("code") != 0:
            raise Exception(body.get("msg", "api code error"))

        data = body["data"]

        if "images" in data:
            images = []
            for image_url in data["images"]:
                images.append(Image(image_url, save_media_to_tmp(image_url, ".jpg")))

            audio = None
            if "music_info" in data:
                title = data["music_info"]["title"]
                audio_url = data["music_info"]["play"]
                audio = Audio(audio_url, title, save_media_to_tmp(audio_url, ".mp3"))

            return Collection(images, audio)

        elif "play" in data:
            video_url = data["play"]
            width = data.get("width")
            height = data.get("height")
            duration = data.get("duration")

            return Video(
                video_url,
                save_media_to_tmp(video_url, ".mp4", max_size=max_video_size),
                width=width,
                height=height,
                duration=duration,
            )

        raise Exception(body.get("msg", "api code error"))
