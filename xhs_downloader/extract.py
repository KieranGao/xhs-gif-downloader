"""从笔记页面的 ``__INITIAL_STATE__`` 中提取 Live Photo 视频。

页面里的数据是一段 JavaScript 对象字面量，而不是独立的 JSON 资源。
这里没有用正则去截取整段对象（对象内部一旦出现 ``}`` 或 ``;`` 就会被截断），
而是先定位赋值语句，再做一次考虑字符串与转义的括号配平扫描，最后把
JavaScript 的 ``undefined`` 转成 ``null`` 交给标准库解析。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

__all__ = [
    "ExtractionError",
    "VideoAsset",
    "extract_note_id",
    "parse_initial_state",
    "pick_live_photo",
    "pick_live_photos",
]

_STATE_MARKER = "window.__INITIAL_STATE__"
_NOTE_ID_PATTERNS = (
    re.compile(r"/explore/([0-9a-f]{24})"),
    re.compile(r"/discovery/item/([0-9a-f]{24})"),
    re.compile(r"/([0-9a-f]{24})(?:[/?#]|$)"),
)

# 同一段 Live Photo 通常提供多种编码，按兼容性从高到低尝试。
_CODEC_PRIORITY = ("h264", "h265", "av1", "EF4", "EF5", "EF6", "EF7")


class ExtractionError(RuntimeError):
    """页面结构不符合预期，无法提取笔记或视频。"""


@dataclass(frozen=True)
class VideoAsset:
    """一个可下载的 Live Photo 视频。"""

    url: str
    codec: str
    quality: str
    origin: str  # "stream" 来自 stream 字段，"infoList" 来自兜底的 infoList


def extract_note_id(url: str) -> str:
    """从笔记链接中取出 24 位十六进制笔记 ID。"""
    for pattern in _NOTE_ID_PATTERNS:
        match = pattern.search(url)
        if match:
            return match.group(1)
    raise ExtractionError(f"无法从链接中解析笔记 ID：{url}")


def parse_initial_state(html: str) -> Dict[str, Any]:
    """解析页面中的 ``window.__INITIAL_STATE__`` 对象。"""
    start = _find_state_object(html)
    if start is None:
        raise ExtractionError(
            "页面中未找到 __INITIAL_STATE__，可能是登录页，或笔记页面结构已变更"
        )

    literal = _scan_object(html, start)
    if literal is None:
        raise ExtractionError("__INITIAL_STATE__ 对象不完整，无法解析")

    try:
        state = json.loads(_javascript_to_json(literal))
    except json.JSONDecodeError as exc:
        raise ExtractionError(f"__INITIAL_STATE__ 不是合法 JSON：{exc}") from exc

    if not isinstance(state, dict):
        raise ExtractionError("__INITIAL_STATE__ 顶层不是对象")
    return state


def pick_live_photo(state: Dict[str, Any], note_id: str) -> VideoAsset:
    """返回第一张 Live Photo 视频，兼容只取单张的调用方。"""
    return pick_live_photos(state, note_id)[0]


def pick_live_photos(state: Dict[str, Any], note_id: str) -> List[VideoAsset]:
    """按图片顺序返回笔记内全部 Live Photo 视频，优先高清 H.264。"""
    note = _locate_note(state, note_id)
    images = note.get("imageList") or []
    if not isinstance(images, list):
        raise ExtractionError("笔记数据中的 imageList 格式异常")

    assets: List[VideoAsset] = []
    for image in images:
        if not isinstance(image, dict) or not image.get("livePhoto"):
            continue
        asset = _asset_from_stream(image.get("stream") or {})
        if asset is None:
            asset = _asset_from_info_list(image.get("infoList") or [])
        if asset is not None:
            assets.append(asset)

    if not assets:
        raise ExtractionError(
            "该笔记没有可用的 Live Photo 视频（可能不是动图，或内容需要登录才能查看）"
        )
    return assets


def _find_state_object(html: str) -> Optional[int]:
    """返回 ``window.__INITIAL_STATE__ = {`` 中左花括号的下标。"""
    marker = html.find(_STATE_MARKER)
    while marker != -1:
        brace = html.find("{", marker + len(_STATE_MARKER))
        if brace == -1:
            return None
        assignment = html[marker + len(_STATE_MARKER):brace]
        # 只接受直接赋值的写法，排除 JSON.parse("...") 之类的间接形式。
        if "=" in assignment and assignment.split("=", 1)[1].strip() == "":
            return brace
        marker = html.find(_STATE_MARKER, marker + len(_STATE_MARKER))
    return None


def _scan_object(text: str, start: int) -> Optional[str]:
    """从 ``start`` 处的左花括号开始做配平扫描，返回完整对象字面量。"""
    depth = 0
    in_string = False
    quote = ""
    escaped = False

    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                in_string = False
            continue

        if char in "\"'":
            in_string = True
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def _javascript_to_json(literal: str) -> str:
    """把字符串之外的 ``undefined`` 令牌替换成 ``null``。"""
    output: List[str] = []
    in_string = False
    quote = ""
    escaped = False
    index = 0
    length = len(literal)

    while index < length:
        char = literal[index]
        if in_string:
            output.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                in_string = False
            index += 1
            continue

        if char in "\"'":
            in_string = True
            quote = char
            output.append(char)
            index += 1
            continue

        if literal.startswith("undefined", index) and _is_token_boundary(
            literal, index, len("undefined")
        ):
            output.append("null")
            index += len("undefined")
            continue

        output.append(char)
        index += 1

    return "".join(output)


def _is_token_boundary(text: str, start: int, length: int) -> bool:
    before = text[start - 1] if start > 0 else ""
    after = text[start + length] if start + length < len(text) else ""
    identifier_chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_$"
    return before not in identifier_chars and after not in identifier_chars


def _locate_note(state: Dict[str, Any], note_id: str) -> Dict[str, Any]:
    """定位笔记详情：先按 ID 取，失败后再遍历匹配 noteId。"""
    detail_map = (state.get("note") or {}).get("noteDetailMap") or {}
    if not isinstance(detail_map, dict):
        return {}

    entry = detail_map.get(note_id)
    if isinstance(entry, dict):
        note = entry.get("note") or {}
        if isinstance(note, dict) and note:
            return note

    for value in detail_map.values():
        if not isinstance(value, dict):
            continue
        note = value.get("note") or {}
        if isinstance(note, dict) and note.get("noteId") == note_id:
            return note
    return {}


def _asset_from_stream(stream: Dict[str, Any]) -> Optional[VideoAsset]:
    if not isinstance(stream, dict):
        return None

    ordered_codecs = list(_CODEC_PRIORITY)
    ordered_codecs += [codec for codec in stream if codec not in _CODEC_PRIORITY]

    for codec in ordered_codecs:
        variants = stream.get(codec)
        if not isinstance(variants, list):
            continue
        url, quality = _best_variant(variants)
        if url:
            return VideoAsset(
                url=url, codec=str(codec), quality=quality, origin="stream"
            )
    return None


def _best_variant(variants: List[Any]) -> Tuple[str, str]:
    """优先返回 HD 变体，否则退化为第一个带地址的变体。"""
    for variant in variants:
        if not isinstance(variant, dict) or variant.get("qualityType") != "HD":
            continue
        url = variant.get("masterUrl") or variant.get("url")
        if url:
            return url, "HD"

    for variant in variants:
        if not isinstance(variant, dict):
            continue
        url = variant.get("masterUrl") or variant.get("url")
        if url:
            return url, str(variant.get("qualityType") or "unknown")
    return "", ""


def _asset_from_info_list(info_list: List[Any]) -> Optional[VideoAsset]:
    if not isinstance(info_list, list):
        return None
    for info in info_list:
        if not isinstance(info, dict):
            continue
        url = info.get("url") or ""
        if "mp4" in url:
            return VideoAsset(
                url=url,
                codec="unknown",
                quality=str(info.get("imageScene") or "unknown"),
                origin="infoList",
            )
    return None
