"""调用 ffmpeg 把视频转换为 GIF。"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional

__all__ = ["ConversionError", "find_ffmpeg", "to_gif"]

_LOGGER = logging.getLogger(__name__)


class ConversionError(RuntimeError):
    """ffmpeg 不可用或转换失败。"""


def find_ffmpeg() -> Optional[str]:
    """按 PATH → imageio-ffmpeg 自带二进制的顺序查找 ffmpeg。"""
    executable = shutil.which("ffmpeg")
    if executable:
        return executable

    try:
        import imageio_ffmpeg
    except ImportError:
        return None

    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (RuntimeError, OSError):
        return None


def to_gif(
    source: Path,
    target: Path,
    width: int,
    fps: int,
    colors: int,
    timeout: float = 180.0,
) -> None:
    """用两遍调色板法把 ``source`` 转成 GIF。

    第一段 ``palettegen`` 依据整段视频生成调色板，第二段 ``paletteuse``
    再套用该调色板；相比直接编码，渐变色块会明显更干净。
    """
    executable = find_ffmpeg()
    if not executable:
        raise ConversionError(
            "未找到 ffmpeg，请安装 ffmpeg，或执行 pip install imageio-ffmpeg"
        )

    filters = (
        f"fps={fps},"
        f"scale={width}:-1:flags=lanczos,"
        "split[s0][s1];"
        f"[s0]palettegen=max_colors={colors}:stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=bayer:bayer_scale=3"
    )
    command = [
        executable,
        "-y",
        "-loglevel", "error",
        "-i", str(source),
        "-vf", filters,
        "-loop", "0",
        str(target),
    ]
    _LOGGER.debug("执行：%s", " ".join(command))

    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired as exc:
        raise ConversionError(f"GIF 转换超时（{timeout:.0f} 秒）") from exc
    except OSError as exc:
        raise ConversionError(f"无法执行 ffmpeg：{exc}") from exc

    if result.returncode != 0:
        lines = [line for line in (result.stderr or "").splitlines() if line.strip()]
        detail = lines[-1] if lines else "未知错误"
        raise ConversionError(f"GIF 转换失败：{detail}")
