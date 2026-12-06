import base64
import html
import mimetypes
import re
from datetime import datetime, timezone
from typing import Any, Optional

import requests
from playwright.sync_api import sync_playwright

from api.http_client import DEFAULT_HEADERS

IMAGE_FETCH_TIMEOUT = 15
MAX_CARD_IMAGE_BYTES = 15 * 1024 * 1024

X_LOGO_SVG = (
    '<svg viewBox="0 0 24 24" class="x-logo" aria-hidden="true">'
    '<path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/>'
    "</svg>"
)

VERIFIED_PATH = (
    "M20.396 11c-.018-.646-.215-1.275-.57-1.816-.354-.54-.852-.972-1.438-1.246."
    "223-.607.27-1.264.14-1.897-.131-.634-.437-1.218-.882-1.687-.47-.445-1.053-.75-1.687-.882."
    "633-.13-1.29-.083-1.897.14-.273-.587-.704-1.086-1.245-1.44S11.647 1.62 11 1.604c-"
    ".646.017-1.273.213-1.813.568s-.969.854-1.24 1.44c-.608-.223-1.267-.272-1.902-.14-"
    ".635.13-1.22.436-1.69.882-.445.47-.749 1.055-.878 1.688-.13.633-.08 1.29.144 1.896-"
    ".587.274-1.087.705-1.443 1.245-.356.54-.555 1.17-.574 1.817.02.647.218 1.276.574 1.817."
    "356.54.856.972 1.443 1.245-.224.606-.274 1.263-.144 1.896.13.634.433 1.218.877 1.688."
    "47.443 1.054.747 1.687.878.633.132 1.29.084 1.897-.136.274.586.705 1.084 1.246 1.439."
    "54.354 1.17.551 1.816.569.647-.016 1.276-.213 1.817-.567s.972-.854 1.245-1.44c"
    ".604.239 1.266.296 1.903.164.636-.132 1.22-.447 1.68-.907.46-.46.776-1.044.908-1.681s"
    ".075-1.299-.165-1.903c.586-.274 1.084-.705 1.439-1.246.354-.54.551-1.17.569-1.816z"
    "M9.662 14.85l-3.429-3.428 1.293-1.302 2.072 2.072 4.4-4.794 1.347 1.246z"
)

ICON_REPLY = (
    '<svg viewBox="0 0 24 24" class="action-icon"><path d="M1.751 10c0-4.42 3.584-8 8.005-8h4.366'
    'c4.49 0 8.129 3.64 8.129 8.13 0 2.96-1.607 5.68-4.196 7.11l-8.054 4.46v-3.69h-.067'
    'c-4.49.1-8.183-3.51-8.183-8.01zm8.005-6c-3.317 0-6.005 2.69-6.005 6 0 3.37 2.77 6.08 6.138 6.01'
    'l.351-.01h1.761v2.3l5.087-2.81c1.951-1.08 3.163-3.13 3.163-5.36 0-3.39-2.744-6.13-6.129-6.13H9.756z"/></svg>'
)

ICON_REPOST = (
    '<svg viewBox="0 0 24 24" class="action-icon"><path d="M4.5 3.88l4.432 4.14-1.364 1.46L5.5 7.55'
    'V16c0 1.1.896 2 2 2H13v2H7.5c-2.209 0-4-1.79-4-4V7.55L1.432 9.48.068 8.02 4.5 3.88zM16.5 6H11V4h5.5'
    'c2.209 0 4 1.79 4 4v8.45l2.068-1.93 1.364 1.46-4.432 4.14-4.432-4.14 1.364-1.46 2.068 1.93V8'
    'c0-1.1-.896-2-2-2z"/></svg>'
)

ICON_REPOST_SM = (
    '<svg viewBox="0 0 24 24" class="repost-sm-icon"><path d="M4.5 3.88l4.432 4.14-1.364 1.46L5.5 7.55'
    'V16c0 1.1.896 2 2 2H13v2H7.5c-2.209 0-4-1.79-4-4V7.55L1.432 9.48.068 8.02 4.5 3.88zM16.5 6H11V4h5.5'
    'c2.209 0 4 1.79 4 4v8.45l2.068-1.93 1.364 1.46-4.432 4.14-4.432-4.14 1.364-1.46 2.068 1.93V8'
    'c0-1.1-.896-2-2-2z"/></svg>'
)

ICON_LIKE = (
    '<svg viewBox="0 0 24 24" class="action-icon"><path d="M16.697 5.5c-1.222-.06-2.679.51-3.89 2.16'
    'l-.805 1.09-.806-1.09C9.984 6.01 8.526 5.44 7.304 5.5c-1.243.07-2.349.78-2.91 1.91-.552 1.12'
    '-.633 2.78.479 4.82 1.074 1.97 3.257 4.27 7.129 6.61 3.87-2.34 6.052-4.64 7.126-6.61'
    ' 1.111-2.04 1.03-3.7.477-4.82-.561-1.13-1.666-1.84-2.908-1.91zm4.187 7.69c-1.351 2.48-4.001 5.12'
    '-8.379 7.67l-.503.3-.504-.3c-4.379-2.55-7.029-5.19-8.382-7.67-1.36-2.5-1.41-4.86-.514-6.67'
    '.887-1.79 2.647-2.91 4.601-3.01 1.651-.09 3.368.56 4.798 2.01 1.429-1.45 3.146-2.1 4.796-2.01'
    ' 1.954.1 3.714 1.22 4.601 3.01.896 1.81.846 4.17-.514 6.67z"/></svg>'
)

ICON_BOOKMARK = (
    '<svg viewBox="0 0 24 24" class="action-icon"><path d="M4 4.5C4 3.12 5.119 2 6.5 2h11C18.881 2'
    ' 20 3.12 20 4.5v18.44l-8-5.71-8 5.71V4.5zM6.5 4c-.276 0-.5.22-.5.5v14.56l6-4.29 6 4.29V4.5'
    'c0-.28-.224-.5-.5-.5h-11z"/></svg>'
)

ICON_SHARE = (
    '<svg viewBox="0 0 24 24" class="action-icon"><path d="M12 2.59l5.7 5.7-1.41 1.42L13 6.41V16h-2'
    'V6.41l-3.3 3.3-1.41-1.42L12 2.59zM21 15l-.02 3.51c0 1.38-1.12 2.49-2.5 2.49H5.5'
    'c-1.38 0-2.5-1.12-2.5-2.5V15h2v3.5c0 .28.22.5.5.5h12.98c.28 0 .5-.22.5-.5L19 15h2z"/></svg>'
)

ICON_PLAY = (
    '<svg viewBox="0 0 24 24" class="play-icon"><path d="M8 5.14v14l11-7-11-7z"/></svg>'
)

ICON_INFO = (
    '<svg viewBox="0 0 24 24" class="note-icon"><path d="M12 1.75C6.34 1.75 1.75 6.34 1.75 12'
    'S6.34 22.25 12 22.25 22.25 17.66 22.25 12 17.66 1.75 12 1.75zm-.25 5.75a1.25 1.25 0 1 1 2.5 0'
    ' 1.25 1.25 0 0 1-2.5 0zm1.5 9.75h-2.5v-1.5h.5v-4.25h-.5V10h2v5.75h.5v1.5z"/></svg>'
)

PLAIN_TEXT_TOKEN_RE = re.compile(r"(https?://\S+|@[A-Za-z0-9_]+|#[A-Za-z0-9_\u0400-\u04FF]+|\$[A-Za-z][A-Za-z0-9_]*)")


def _fetch_data_uri(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    try:
        response = requests.get(url, headers=DEFAULT_HEADERS, timeout=IMAGE_FETCH_TIMEOUT)
        response.raise_for_status()
        content = response.content
        if not content or len(content) > MAX_CARD_IMAGE_BYTES:
            return None
        content_type = response.headers.get("Content-Type", "").split(";")[0].strip()
        if not content_type.startswith("image/"):
            guessed, _ = mimetypes.guess_type(url.split("?")[0])
            content_type = guessed or "image/jpeg"
        encoded = base64.b64encode(content).decode("ascii")
        return f"data:{content_type};base64,{encoded}"
    except Exception:
        return None


def _format_compact_number(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return ""
    num = int(value)
    if num < 1000:
        return str(num)
    if num < 1_000_000:
        formatted = f"{num / 1000:.1f}".rstrip("0").rstrip(".")
        return f"{formatted}K"
    if num < 1_000_000_000:
        formatted = f"{num / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{formatted}M"
    formatted = f"{num / 1_000_000_000:.1f}".rstrip("0").rstrip(".")
    return f"{formatted}B"


def _format_timestamp(tweet: dict[str, Any]) -> str:
    dt: Optional[datetime] = None
    timestamp = tweet.get("created_timestamp")
    if isinstance(timestamp, (int, float)):
        dt = datetime.fromtimestamp(timestamp, tz=timezone.utc).astimezone()
    else:
        created_at = tweet.get("created_at")
        if isinstance(created_at, str) and created_at.strip():
            try:
                dt = datetime.strptime(created_at.strip(), "%a %b %d %H:%M:%S %z %Y").astimezone()
            except ValueError:
                dt = None

    if not dt:
        return ""

    hour_str = dt.strftime("%I:%M %p").lstrip("0")
    date_str = f"{dt.strftime('%b')} {dt.day}, {dt.year}"
    return f"{hour_str} · {date_str}"


def _format_duration(seconds: Any) -> str:
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        return ""
    total = int(round(seconds))
    mins, secs = divmod(total, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def _verified_badge_svg(verification: Any, small: bool = False) -> str:
    if not isinstance(verification, dict) or not verification.get("verified"):
        return ""

    badge_type = verification.get("type")
    cls = "verified-badge verified-badge-sm" if small else "verified-badge"

    if badge_type == "organization":
        return (
            f'<svg viewBox="0 0 22 22" class="{cls}" aria-label="Verified organization">'
            f'<path fill="#e2b719" d="{VERIFIED_PATH}"/>'
            "</svg>"
        )
    if badge_type == "government":
        return (
            f'<svg viewBox="0 0 22 22" class="{cls}" aria-label="Verified government">'
            f'<path fill="#829aab" d="{VERIFIED_PATH}"/>'
            "</svg>"
        )
    return (
        f'<svg viewBox="0 0 22 22" class="{cls}" aria-label="Verified account">'
        f'<path fill="#1d9bf0" d="{VERIFIED_PATH}"/>'
        "</svg>"
    )


def _utf16_slice(utf16_bytes: bytes, start: int, end: int) -> str:
    start = max(0, start)
    end = max(start, min(end, len(utf16_bytes) // 2))
    return utf16_bytes[start * 2 : end * 2].decode("utf-16-le", errors="replace")


def _highlight_plain_text(text: str) -> str:
    parts: list[str] = []
    last = 0
    for match in PLAIN_TEXT_TOKEN_RE.finditer(text):
        if match.start() > last:
            parts.append(html.escape(text[last : match.start()]))
        token = match.group(0)
        display = re.sub(r"^https?://", "", token) if token.startswith("http") else token
        parts.append(f'<span class="x-link">{html.escape(display)}</span>')
        last = match.end()
    if last < len(text):
        parts.append(html.escape(text[last:]))
    return "".join(parts)


def _extract_reply_handle(tweet: dict[str, Any]) -> Optional[str]:
    replying_to = tweet.get("replying_to")
    if isinstance(replying_to, str) and replying_to.strip():
        return replying_to.strip().lstrip("@")
    if isinstance(replying_to, dict) and isinstance(replying_to.get("screen_name"), str):
        handle = replying_to["screen_name"].strip().lstrip("@")
        return handle or None
    return None


def _iter_rich_text_segments(
    tweet: dict[str, Any],
    strip_reply_prefix: bool = True,
) -> Optional[list[tuple[str, str, Optional[dict[str, Any]]]]]:
    raw_info = tweet.get("raw_text")
    if not isinstance(raw_info, dict) or not isinstance(raw_info.get("text"), str):
        return None

    raw_text = raw_info["text"]
    utf16_bytes = raw_text.encode("utf-16-le")
    total_units = len(utf16_bytes) // 2

    display_range = raw_info.get("display_text_range")
    range_start = 0
    range_end = total_units
    if (
        isinstance(display_range, list)
        and len(display_range) == 2
        and isinstance(display_range[0], int)
        and isinstance(display_range[1], int)
    ):
        if strip_reply_prefix:
            range_start = max(0, min(display_range[0], total_units))
        range_end = max(range_start, min(display_range[1], total_units))

    quote = tweet.get("quote")
    quote_id = str(quote.get("id")) if isinstance(quote, dict) and quote.get("id") else None

    facets = raw_info.get("facets")
    if not isinstance(facets, list):
        facets = []

    valid_facets = []
    for facet in facets:
        if not isinstance(facet, dict):
            continue
        indices = facet.get("indices")
        if (
            not isinstance(indices, list)
            or len(indices) != 2
            or not isinstance(indices[0], int)
            or not isinstance(indices[1], int)
        ):
            continue
        f_start, f_end = indices
        if f_end <= range_start or f_start >= range_end:
            continue
        valid_facets.append((max(f_start, range_start), min(f_end, range_end), facet))

    valid_facets.sort(key=lambda item: (item[0], item[1]))

    segments: list[tuple[str, str, Optional[dict[str, Any]]]] = []
    cursor = range_start

    for f_start, f_end, facet in valid_facets:
        if f_start < cursor:
            continue

        if f_start > cursor:
            segments.append(("text", _utf16_slice(utf16_bytes, cursor, f_start), None))

        facet_type = facet.get("type", "")
        slice_text = _utf16_slice(utf16_bytes, f_start, f_end)

        if facet_type == "media":
            pass
        elif facet_type == "url":
            replacement = facet.get("replacement") or ""
            is_trailing_quote = (
                quote_id is not None
                and f_end == range_end
                and (f"/status/{quote_id}" in replacement)
            )
            if not is_trailing_quote:
                segments.append(("url", slice_text, facet))
        else:
            segments.append((facet_type, slice_text, facet))

        cursor = f_end

    if cursor < range_end:
        segments.append(("text", _utf16_slice(utf16_bytes, cursor, range_end), None))

    return segments


def extract_tweet_text(tweet: dict[str, Any]) -> Optional[str]:
    """Extract clean plain text from a tweet payload, stripping trailing media/quote URLs."""
    segments = _iter_rich_text_segments(tweet, strip_reply_prefix=bool(_extract_reply_handle(tweet)))
    if segments is None:
        fallback = (tweet.get("text") or "").strip()
        return fallback or None

    parts: list[str] = []
    for kind, slice_text, facet in segments:
        if kind == "url" and facet is not None:
            parts.append(facet.get("replacement") or facet.get("display") or slice_text)
        else:
            parts.append(slice_text)

    result = "".join(parts).strip()
    return result or None


def _render_rich_text_html(tweet: dict[str, Any], strip_reply_prefix: bool = True) -> str:
    segments = _iter_rich_text_segments(tweet, strip_reply_prefix=strip_reply_prefix)
    if segments is None:
        fallback = (tweet.get("text") or "").strip()
        return _highlight_plain_text(fallback) if fallback else ""

    parts: list[str] = []
    for kind, slice_text, facet in segments:
        if kind == "url" and facet is not None:
            replacement = facet.get("replacement") or ""
            display = facet.get("display") or replacement or slice_text
            parts.append(f'<span class="x-link">{html.escape(display)}</span>')
        elif kind in ("mention", "hashtag", "cashtag", "symbol"):
            parts.append(f'<span class="x-link">{html.escape(slice_text)}</span>')
        elif kind == "bold":
            parts.append(f"<strong>{html.escape(slice_text)}</strong>")
        elif kind == "italic":
            parts.append(f"<em>{html.escape(slice_text)}</em>")
        else:
            parts.append(html.escape(slice_text))

    return "".join(parts).strip()


def _render_avatar_html(author: dict[str, Any], small: bool = False) -> str:
    name = author.get("name") or author.get("screen_name") or "X"
    avatar_url = author.get("avatar_url")
    if isinstance(avatar_url, str):
        avatar_url = avatar_url.replace("_normal.", "_400x400.")
    data_uri = _fetch_data_uri(avatar_url)

    verification = author.get("verification")
    is_org = isinstance(verification, dict) and verification.get("type") == "organization"
    shape_class = "avatar-org" if is_org else "avatar-round"
    size_class = "avatar-sm" if small else "avatar-lg"

    if data_uri:
        return f'<img src="{data_uri}" class="avatar {size_class} {shape_class}" alt="">'

    letter = html.escape((name.strip()[:1] or "X").upper())
    return f'<div class="avatar avatar-fallback {size_class} {shape_class}">{letter}</div>'


def _render_media_grid_html(media: Any, is_quote: bool = False) -> str:
    if not isinstance(media, dict):
        return ""

    items = media.get("all")
    if not isinstance(items, list) or not items:
        photos = media.get("photos") or []
        videos = media.get("videos") or []
        items = list(photos) + list(videos)

    if not items:
        return ""

    rendered_cells: list[str] = []
    for item in items[:4]:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == "photo":
            src = _fetch_data_uri(item.get("url"))
            if not src:
                continue
            alt_badge = '<span class="alt-badge">ALT</span>' if item.get("altText") and not is_quote else ""
            rendered_cells.append(f'<div class="media-cell"><img src="{src}" alt="">{alt_badge}</div>')
        elif item_type in ("video", "gif", "animated_gif"):
            thumb_src = _fetch_data_uri(item.get("thumbnail_url"))
            if not thumb_src:
                continue
            dur = _format_duration(item.get("duration"))
            dur_badge = f'<span class="video-duration">{html.escape(dur)}</span>' if dur else ""
            gif_badge = '<span class="video-duration">GIF</span>' if item_type in ("gif", "animated_gif") else ""
            badge = gif_badge or dur_badge
            rendered_cells.append(
                f'<div class="media-cell">'
                f'<img src="{thumb_src}" alt="">'
                f'<div class="play-overlay">{ICON_PLAY}</div>'
                f"{badge}"
                f"</div>"
            )

    count = len(rendered_cells)
    if count == 0:
        return ""

    if count == 1:
        single_item = items[0]
        w = single_item.get("width")
        h = single_item.get("height")
        style = ""
        if isinstance(w, (int, float)) and isinstance(h, (int, float)) and w > 0 and h > 0:
            ratio = w / h
            # Keep tall images from exceeding reasonable vertical bounds
            if ratio < 0.55:
                style = ' style="aspect-ratio: 3 / 4;"'
        container_cls = "media-grid media-1 quote-media" if is_quote else "media-grid media-1"
        return f'<div class="{container_cls}"{style}>{rendered_cells[0]}</div>'

    grid_cls = f"media-grid media-{count}" + (" quote-media" if is_quote else "")
    return f'<div class="{grid_cls}">{"".join(rendered_cells)}</div>'


def _render_poll_html(poll: Any) -> str:
    if not isinstance(poll, dict):
        return ""
    choices = poll.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""

    max_pct = max((c.get("percentage", 0) for c in choices if isinstance(c, dict)), default=0)
    rows: list[str] = []
    for choice in choices:
        if not isinstance(choice, dict):
            continue
        label = html.escape(str(choice.get("label", "")))
        pct = choice.get("percentage", 0)
        is_winner = pct == max_pct and max_pct > 0
        bar_cls = "poll-bar poll-bar-win" if is_winner else "poll-bar"
        row_cls = "poll-option poll-win" if is_winner else "poll-option"
        rows.append(
            f'<div class="{row_cls}">'
            f'<div class="{bar_cls}" style="width: {max(0, min(100, pct))}%"></div>'
            f'<span class="poll-label">{label}</span>'
            f'<span class="poll-pct">{pct:.0f}%</span>'
            f"</div>"
        )

    total_votes = poll.get("total_votes")
    time_left = poll.get("time_left_en")
    meta_parts = []
    if isinstance(total_votes, int):
        meta_parts.append(f"{total_votes:,} votes")
    if isinstance(time_left, str) and time_left.strip():
        meta_parts.append(time_left.strip())
    meta = f'<div class="poll-meta">{" · ".join(html.escape(p) for p in meta_parts)}</div>' if meta_parts else ""
    return f'<div class="poll-box">{"".join(rows)}{meta}</div>'


def _render_link_card_html(card: Any) -> str:
    if not isinstance(card, dict):
        return ""
    title = card.get("title")
    domain = card.get("domain")
    if not title and not domain:
        return ""

    image_info = card.get("image")
    image_html = ""
    if isinstance(image_info, dict) and image_info.get("url"):
        img_uri = _fetch_data_uri(image_info["url"])
        if img_uri:
            image_html = f'<div class="link-card-img"><img src="{img_uri}" alt=""></div>'

    domain_html = f'<div class="link-card-domain">{html.escape(str(domain))}</div>' if domain else ""
    title_html = f'<div class="link-card-title">{html.escape(str(title))}</div>' if title else ""
    desc = card.get("description")
    desc_html = (
        f'<div class="link-card-desc">{html.escape(str(desc))}</div>'
        if isinstance(desc, str) and desc.strip() and not image_html
        else ""
    )

    return (
        '<div class="link-card">'
        f"{image_html}"
        f'<div class="link-card-body">{domain_html}{title_html}{desc_html}</div>'
        "</div>"
    )


def _render_quote_html(quote: Any) -> str:
    if not isinstance(quote, dict):
        return ""
    if quote.get("tombstone") or not quote.get("author"):
        msg = quote.get("text") or "This post is unavailable."
        return f'<div class="quote-card quote-tombstone">{html.escape(str(msg))}</div>'

    q_author = quote["author"]
    q_name = html.escape(str(q_author.get("name") or q_author.get("screen_name") or "Unknown"))
    q_handle = html.escape(str(q_author.get("screen_name") or "unknown"))
    q_badge = _verified_badge_svg(q_author.get("verification"), small=True)
    q_avatar = _render_avatar_html(q_author, small=True)
    q_text = _render_rich_text_html(quote, strip_reply_prefix=True)
    q_media = _render_media_grid_html(quote.get("media"), is_quote=True)

    text_block = f'<div class="quote-text">{q_text}</div>' if q_text else ""

    return (
        '<div class="quote-card">'
        '<div class="quote-header">'
        f"{q_avatar}"
        f'<span class="quote-name">{q_name}</span>'
        f"{q_badge}"
        f'<span class="quote-handle">@{q_handle}</span>'
        "</div>"
        f"{text_block}"
        f"{q_media}"
        "</div>"
    )


def _render_community_note_html(note: Any) -> str:
    if not isinstance(note, dict) or not isinstance(note.get("text"), str):
        return ""
    note_text = _highlight_plain_text(note["text"].strip())
    return (
        '<div class="community-note">'
        '<div class="community-note-header">'
        f"{ICON_INFO}"
        "<span>Readers added context they thought people might want to know</span>"
        "</div>"
        f'<div class="community-note-body">{note_text}</div>'
        "</div>"
    )


def _build_post_html(tweet: dict[str, Any]) -> str:
    author = tweet.get("author") if isinstance(tweet.get("author"), dict) else {}
    author_name = html.escape(str(author.get("name") or author.get("screen_name") or "Unknown"))
    screen_name = html.escape(str(author.get("screen_name") or "unknown"))
    badge_svg = _verified_badge_svg(author.get("verification"), small=False)
    avatar_html = _render_avatar_html(author, small=False)

    repost_banner_html = ""
    reposted_by = tweet.get("reposted_by")
    if isinstance(reposted_by, dict) and reposted_by.get("name"):
        reposter = html.escape(str(reposted_by["name"]))
        repost_banner_html = (
            '<div class="repost-banner">'
            f"{ICON_REPOST_SM}"
            f"<span>{reposter} reposted</span>"
            "</div>"
        )

    reply_html = ""
    reply_handle = _extract_reply_handle(tweet)
    if reply_handle:
        reply_html = (
            '<div class="replying-to">'
            f'Replying to <span class="x-link">@{html.escape(reply_handle)}</span>'
            "</div>"
        )

    body_text = _render_rich_text_html(tweet, strip_reply_prefix=bool(reply_handle))
    body_html = f'<div class="post-text">{body_text}</div>' if body_text else ""

    media_html = _render_media_grid_html(tweet.get("media"), is_quote=False)
    poll_html = _render_poll_html(tweet.get("poll"))
    quote_html = _render_quote_html(tweet.get("quote"))
    card_html = _render_link_card_html(tweet.get("card")) if not media_html and not quote_html else ""
    note_html = _render_community_note_html(tweet.get("community_note"))

    timestamp_str = _format_timestamp(tweet)
    views_str = _format_compact_number(tweet.get("views"))
    meta_parts: list[str] = []
    if timestamp_str:
        meta_parts.append(f"<span>{html.escape(timestamp_str)}</span>")
    if views_str:
        meta_parts.append(
            f'<span><strong class="views-count">{html.escape(views_str)}</strong> Views</span>'
        )
    meta_html = (
        f'<div class="post-meta">{" · ".join(meta_parts)}</div>' if meta_parts else ""
    )

    replies_str = _format_compact_number(tweet.get("replies"))
    reposts_raw = tweet.get("retweets") if tweet.get("retweets") is not None else tweet.get("reposts")
    reposts_str = _format_compact_number(reposts_raw)
    likes_str = _format_compact_number(tweet.get("likes"))
    bookmarks_str = _format_compact_number(tweet.get("bookmarks"))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}

  html, body {{
    background: #000000;
    color: #e7e9ea;
    font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans", Helvetica, Arial, sans-serif, "Noto Color Emoji", "Apple Color Emoji", "Segoe UI Emoji";
    -webkit-font-smoothing: antialiased;
    width: 600px;
  }}

  .post-card {{
    width: 600px;
    background: #000000;
    padding: 16px 16px 12px 16px;
  }}

  .repost-banner {{
    display: flex;
    align-items: center;
    gap: 8px;
    color: #71767b;
    font-size: 13px;
    font-weight: 700;
    line-height: 16px;
    margin-bottom: 6px;
    padding-left: 28px;
  }}

  .repost-sm-icon {{
    width: 16px;
    height: 16px;
    fill: #71767b;
    flex-shrink: 0;
  }}

  .post-header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }}

  .author-block {{
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }}

  .avatar {{
    object-fit: cover;
    flex-shrink: 0;
    background: #16181c;
  }}

  .avatar-lg {{
    width: 40px;
    height: 40px;
  }}

  .avatar-sm {{
    width: 20px;
    height: 20px;
  }}

  .avatar-round {{
    border-radius: 9999px;
  }}

  .avatar-org {{
    border-radius: 4px;
  }}

  .avatar-fallback {{
    display: flex;
    align-items: center;
    justify-content: center;
    background: #1d9bf0;
    color: #ffffff;
    font-weight: 700;
    font-size: 16px;
  }}

  .author-names {{
    display: flex;
    flex-direction: column;
    min-width: 0;
  }}

  .name-row {{
    display: flex;
    align-items: center;
    gap: 3px;
    min-width: 0;
  }}

  .author-name {{
    font-size: 15px;
    font-weight: 700;
    line-height: 20px;
    color: #e7e9ea;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}

  .verified-badge {{
    width: 18.75px;
    height: 18.75px;
    flex-shrink: 0;
  }}

  .verified-badge-sm {{
    width: 16px;
    height: 16px;
  }}

  .author-handle {{
    font-size: 15px;
    font-weight: 400;
    line-height: 20px;
    color: #71767b;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}

  .x-logo {{
    width: 20px;
    height: 20px;
    fill: #e7e9ea;
    flex-shrink: 0;
    align-self: flex-start;
    margin-top: 2px;
  }}

  .replying-to {{
    margin-top: 12px;
    font-size: 15px;
    line-height: 20px;
    color: #71767b;
  }}

  .post-text {{
    margin-top: 12px;
    font-size: 17px;
    font-weight: 400;
    line-height: 24px;
    color: #e7e9ea;
    white-space: pre-wrap;
    word-break: break-word;
    overflow-wrap: break-word;
  }}

  .x-link {{
    color: #1d9bf0;
  }}

  .media-grid {{
    margin-top: 12px;
    border-radius: 16px;
    overflow: hidden;
    border: 1px solid #2f3336;
    background: #000000;
    display: grid;
    gap: 2px;
  }}

  .media-1 {{
    grid-template-columns: 1fr;
  }}

  .media-1 .media-cell img {{
    width: 100%;
    height: 100%;
    max-height: 700px;
    display: block;
    object-fit: cover;
  }}

  .media-2 {{
    grid-template-columns: 1fr 1fr;
    aspect-ratio: 16 / 9;
  }}

  .media-3 {{
    grid-template-columns: 1fr 1fr;
    grid-template-rows: 1fr 1fr;
    aspect-ratio: 16 / 9;
  }}

  .media-3 .media-cell:first-child {{
    grid-row: 1 / span 2;
  }}

  .media-4 {{
    grid-template-columns: 1fr 1fr;
    grid-template-rows: 1fr 1fr;
    aspect-ratio: 16 / 9;
  }}

  .media-cell {{
    position: relative;
    overflow: hidden;
    width: 100%;
    height: 100%;
  }}

  .media-2 .media-cell img,
  .media-3 .media-cell img,
  .media-4 .media-cell img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }}

  .quote-media {{
    margin-top: 10px;
    border-radius: 12px;
  }}

  .alt-badge {{
    position: absolute;
    left: 10px;
    bottom: 10px;
    background: rgba(0, 0, 0, 0.77);
    color: #ffffff;
    font-size: 12px;
    font-weight: 700;
    padding: 2px 5px;
    border-radius: 4px;
    letter-spacing: 0.2px;
  }}

  .play-overlay {{
    position: absolute;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    width: 48px;
    height: 48px;
    border-radius: 9999px;
    background: #1d9bf0;
    border: 4px solid #ffffff;
    display: flex;
    align-items: center;
    justify-content: center;
  }}

  .play-icon {{
    width: 22px;
    height: 22px;
    fill: #ffffff;
    margin-left: 2px;
  }}

  .video-duration {{
    position: absolute;
    left: 10px;
    bottom: 10px;
    background: rgba(0, 0, 0, 0.77);
    color: #ffffff;
    font-size: 12px;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 4px;
  }}

  .quote-card {{
    margin-top: 12px;
    border: 1px solid #2f3336;
    border-radius: 16px;
    padding: 12px;
    background: #000000;
  }}

  .quote-tombstone {{
    color: #71767b;
    font-size: 14px;
    background: #16181c;
  }}

  .quote-header {{
    display: flex;
    align-items: center;
    gap: 5px;
    min-width: 0;
  }}

  .quote-name {{
    font-size: 15px;
    font-weight: 700;
    color: #e7e9ea;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}

  .quote-handle {{
    font-size: 15px;
    color: #71767b;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}

  .quote-text {{
    margin-top: 4px;
    font-size: 15px;
    line-height: 20px;
    color: #e7e9ea;
    white-space: pre-wrap;
    word-break: break-word;
  }}

  .link-card {{
    margin-top: 12px;
    border: 1px solid #2f3336;
    border-radius: 16px;
    overflow: hidden;
  }}

  .link-card-img img {{
    width: 100%;
    max-height: 300px;
    object-fit: cover;
    display: block;
    border-bottom: 1px solid #2f3336;
  }}

  .link-card-body {{
    padding: 12px;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }}

  .link-card-domain {{
    font-size: 13px;
    line-height: 16px;
    color: #71767b;
  }}

  .link-card-title {{
    font-size: 15px;
    line-height: 20px;
    color: #e7e9ea;
  }}

  .link-card-desc {{
    font-size: 14px;
    line-height: 18px;
    color: #71767b;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }}

  .poll-box {{
    margin-top: 12px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }}

  .poll-option {{
    position: relative;
    height: 32px;
    border-radius: 4px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 12px;
    font-size: 15px;
    overflow: hidden;
    color: #e7e9ea;
  }}

  .poll-win {{
    font-weight: 700;
  }}

  .poll-bar {{
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    background: #333639;
    border-radius: 4px;
    z-index: 0;
  }}

  .poll-bar-win {{
    background: rgba(29, 155, 240, 0.55);
  }}

  .poll-label, .poll-pct {{
    position: relative;
    z-index: 1;
  }}

  .poll-meta {{
    margin-top: 4px;
    font-size: 15px;
    color: #71767b;
  }}

  .community-note {{
    margin-top: 12px;
    border: 1px solid #2f3336;
    border-radius: 12px;
    overflow: hidden;
  }}

  .community-note-header {{
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 10px 12px;
    background: #16181c;
    font-size: 14px;
    font-weight: 700;
    color: #e7e9ea;
    border-bottom: 1px solid #2f3336;
  }}

  .note-icon {{
    width: 18px;
    height: 18px;
    fill: #1d9bf0;
    flex-shrink: 0;
  }}

  .community-note-body {{
    padding: 12px;
    font-size: 14px;
    line-height: 19px;
    color: #e7e9ea;
    white-space: pre-wrap;
    word-break: break-word;
  }}

  .post-meta {{
    margin-top: 16px;
    padding-bottom: 14px;
    border-bottom: 1px solid #2f3336;
    font-size: 15px;
    line-height: 20px;
    color: #71767b;
  }}

  .views-count {{
    color: #e7e9ea;
    font-weight: 700;
  }}

  .action-bar {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 4px 2px 4px;
    border-top: none;
  }}

  .action-item {{
    display: flex;
    align-items: center;
    gap: 5px;
    color: #71767b;
    font-size: 13px;
    line-height: 16px;
  }}

  .action-icon {{
    width: 18.75px;
    height: 18.75px;
    fill: #71767b;
  }}
</style>
</head>
<body>
  <div class="post-card" id="post-card">
    {repost_banner_html}
    <div class="post-header">
      <div class="author-block">
        {avatar_html}
        <div class="author-names">
          <div class="name-row">
            <span class="author-name">{author_name}</span>
            {badge_svg}
          </div>
          <div class="author-handle">@{screen_name}</div>
        </div>
      </div>
      {X_LOGO_SVG}
    </div>
    {reply_html}
    {body_html}
    {media_html}
    {poll_html}
    {quote_html}
    {card_html}
    {note_html}
    {meta_html}
    <div class="action-bar">
      <div class="action-item">{ICON_REPLY}<span>{html.escape(replies_str)}</span></div>
      <div class="action-item">{ICON_REPOST}<span>{html.escape(reposts_str)}</span></div>
      <div class="action-item">{ICON_LIKE}<span>{html.escape(likes_str)}</span></div>
      <div class="action-item">{ICON_BOOKMARK}<span>{html.escape(bookmarks_str)}</span></div>
      <div class="action-item">{ICON_SHARE}</div>
    </div>
  </div>
</body>
</html>"""


def render_x_post_card(tweet: dict[str, Any], output_path: str) -> None:
    """Render an X.com Lights Out post card PNG into output_path using headless Chromium."""
    post_html = _build_post_html(tweet)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            context = browser.new_context(
                viewport={"width": 600, "height": 800},
                device_scale_factor=2,
            )
            page = context.new_page()
            page.set_content(post_html, wait_until="load")
            card = page.locator("#post-card")
            card.screenshot(path=output_path, type="png")
        finally:
            browser.close()
