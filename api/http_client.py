import os
import re
import tempfile
from typing import Optional

import requests

from api.errors import FileTooLargeError
from api.models import TempFile

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

REQUEST_TIMEOUT = 30
PRECHECK_TIMEOUT = 15


def parse_content_length(value: Optional[str]) -> Optional[int]:
    if not value:
        return None

    try:
        content_length = int(value)
        if content_length > 0:
            return content_length
    except ValueError:
        return None

    return None


def get_remote_file_size(url: str, headers: Optional[dict[str, str]] = None) -> Optional[int]:
    req_headers = headers or DEFAULT_HEADERS
    try:
        with requests.head(url, headers=req_headers, allow_redirects=True, timeout=PRECHECK_TIMEOUT) as head_response:
            head_response.raise_for_status()
            head_size = parse_content_length(head_response.headers.get("Content-Length"))
            if head_size is not None:
                return head_size
    except requests.RequestException:
        pass

    try:
        range_headers = dict(req_headers)
        range_headers["Range"] = "bytes=0-0"
        with requests.get(url, headers=range_headers, stream=True, timeout=PRECHECK_TIMEOUT) as range_response:
            range_response.raise_for_status()

            content_range = range_response.headers.get("Content-Range")
            if content_range:
                match = re.search(r"/([0-9]+)$", content_range)
                if match:
                    return int(match.group(1))

            range_size = parse_content_length(range_response.headers.get("Content-Length"))
            if range_size is not None:
                return range_size
    except requests.RequestException:
        return None

    return None


def _remove_temp_file(path: str) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        return


def _download_to_temp_file(
    url: str,
    temp_file_path: str,
    max_size: Optional[int],
    headers: Optional[dict[str, str]] = None,
) -> int:
    req_headers = headers or DEFAULT_HEADERS
    downloaded_size = 0
    try:
        with requests.get(url, headers=req_headers, stream=True, timeout=REQUEST_TIMEOUT) as response:
            response.raise_for_status()

            with open(temp_file_path, "wb") as file_handle:
                for chunk in response.iter_content(chunk_size=8192):
                    if not chunk:
                        continue

                    downloaded_size += len(chunk)
                    if max_size is not None and downloaded_size > max_size:
                        raise FileTooLargeError(downloaded_size, max_size)

                    file_handle.write(chunk)

        return downloaded_size
    except Exception:
        _remove_temp_file(temp_file_path)
        raise


def save_media_to_tmp(
    url: str,
    suffix: str,
    max_size: Optional[int] = None,
    headers: Optional[dict[str, str]] = None,
) -> TempFile:
    """Download a remote media URL into a temporary file, enforcing an optional byte limit."""
    remote_file_size = get_remote_file_size(url, headers=headers)
    if max_size is not None and remote_file_size is not None and remote_file_size > max_size:
        raise FileTooLargeError(remote_file_size, max_size)

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
        temp_file_path = temp_file.name

    file_size = _download_to_temp_file(url, temp_file_path, max_size=max_size, headers=headers)
    if max_size is not None and file_size > max_size:
        _remove_temp_file(temp_file_path)
        raise FileTooLargeError(file_size, max_size)

    return TempFile(file_size, temp_file_path)
