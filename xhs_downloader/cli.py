"""命令行入口。"""

from __future__ import annotations

import argparse
import logging
import shutil
import tempfile
from pathlib import Path
from typing import Optional, Sequence, Tuple

from . import __version__
from .client import DownloadError, XhsClient
from .converter import ConversionError, to_gif
from .extract import (
    ExtractionError,
    VideoAsset,
    extract_note_id,
    parse_initial_state,
    pick_live_photos,
)

__all__ = ["build_parser", "main"]

_LOGGER = logging.getLogger("xhs_downloader")

_OUTPUT_SUFFIXES = (".mp4", ".gif")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xhs-gif-downloader",
        description="从小红书公开笔记中提取 Live Photo 视频，并转换为 GIF 动图。",
        epilog=(
            "示例：\n"
            "  %(prog)s https://www.xiaohongshu.com/explore/xxxx\n"
            "  %(prog)s <url> --format gif -o demo.gif\n"
            "  %(prog)s <url> --width 360 --fps 12 --colors 96\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", help="小红书笔记链接")
    parser.add_argument(
        "-o", "--output",
        help="输出路径，扩展名可省略；默认使用笔记 ID 作为文件名",
    )
    parser.add_argument(
        "-f", "--format",
        choices=("gif", "mp4", "both"),
        default="both",
        help="输出格式（默认：both）",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="下载笔记内全部 Live Photo（默认只下载第一张）",
    )
    parser.add_argument("--width", type=int, default=480, help="GIF 宽度，像素（默认：480）")
    parser.add_argument("--fps", type=int, default=15, help="GIF 帧率（默认：15）")
    parser.add_argument(
        "--colors", type=int, default=128, help="GIF 调色板颜色数，2-256（默认：128）"
    )
    parser.add_argument(
        "--timeout", type=float, default=20.0, help="单次网络请求超时秒数（默认：20）"
    )
    parser.add_argument("--keep-temp", action="store_true", help="保留临时视频文件")
    parser.add_argument("-v", "--verbose", action="store_true", help="输出调试日志")
    parser.add_argument(
        "-V", "--version", action="version", version=f"%(prog)s {__version__}"
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _validate(parser, args)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(message)s",
    )

    try:
        return _run(args)
    except (ExtractionError, DownloadError, ConversionError) as exc:
        _LOGGER.error("错误：%s", exc)
        return 1
    except OSError as exc:
        _LOGGER.error("文件操作失败：%s", exc)
        return 1
    except KeyboardInterrupt:
        _LOGGER.error("已取消")
        return 130


def _validate(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.width <= 0:
        parser.error("--width 必须大于 0")
    if args.fps <= 0:
        parser.error("--fps 必须大于 0")
    if not 2 <= args.colors <= 256:
        parser.error("--colors 必须在 2 到 256 之间")
    if args.timeout <= 0:
        parser.error("--timeout 必须大于 0")


def _run(args: argparse.Namespace) -> int:
    note_id = extract_note_id(args.url)
    _LOGGER.info("笔记 ID：%s", note_id)

    output_base, output_dir = _resolve_output(args.output, note_id)
    output_dir.mkdir(parents=True, exist_ok=True)

    with XhsClient(timeout=args.timeout) as client:
        _LOGGER.info("获取笔记页面…")
        html = client.fetch_page(args.url)

        _LOGGER.info("解析笔记数据…")
        state = parse_initial_state(html)
        assets = pick_live_photos(state, note_id)
        if not args.all:
            assets = assets[:1]

        total = len(assets)
        if total > 1:
            _LOGGER.info("共找到 %d 张 Live Photo", total)

        temp_dir = Path(tempfile.mkdtemp(prefix="xhs-gif-downloader-"))
        failed = 0
        try:
            for index, asset in enumerate(assets, start=1):
                label = f"第 {index}/{total} 张" if total > 1 else ""
                prefix = f"{label} " if label else ""
                output = (
                    output_base
                    if total == 1
                    else output_base.with_name(f"{output_base.name}_{index}")
                )
                _LOGGER.info(
                    "%s视频：%s 编码，%s 画质", prefix, asset.codec, asset.quality
                )
                try:
                    _save_one(client, asset, output, temp_dir, index, prefix, args)
                except (DownloadError, ConversionError, OSError) as exc:
                    failed += 1
                    _LOGGER.error("%s处理失败：%s", prefix, exc)
        finally:
            if args.keep_temp:
                _LOGGER.info("临时文件保留在：%s", temp_dir)
            else:
                shutil.rmtree(temp_dir, ignore_errors=True)

    return 1 if failed else 0


def _save_one(
    client: XhsClient,
    asset: VideoAsset,
    output_base: Path,
    temp_dir: Path,
    index: int,
    prefix: str,
    args: argparse.Namespace,
) -> None:
    source = temp_dir / f"source_{index}.mp4"

    _LOGGER.info("%s下载视频…", prefix)
    size = client.download(asset.url, source)
    _LOGGER.info("%s下载完成：%s", prefix, _human_size(size))

    mp4_path = output_base.with_suffix(".mp4")
    gif_path = output_base.with_suffix(".gif")

    if args.format in ("mp4", "both"):
        shutil.copyfile(source, mp4_path)
        _LOGGER.info(
            "%s已保存 MP4：%s（%s）",
            prefix,
            mp4_path,
            _human_size(mp4_path.stat().st_size),
        )

    if args.format in ("gif", "both"):
        gif_source = mp4_path if args.format == "both" else source
        _LOGGER.info(
            "%s转换 GIF（宽 %dpx，%dfps，%d 色）…",
            prefix,
            args.width,
            args.fps,
            args.colors,
        )
        to_gif(gif_source, gif_path, args.width, args.fps, args.colors)
        _LOGGER.info(
            "%s已保存 GIF：%s（%s）",
            prefix,
            gif_path,
            _human_size(gif_path.stat().st_size),
        )


def _resolve_output(
    output: Optional[str], note_id: str
) -> Tuple[Path, Path]:
    """把 ``-o`` 拆成不含扩展名的输出前缀与输出目录。"""
    if not output:
        return Path(note_id), Path(".")

    path = Path(output).expanduser()
    name = path.name
    for suffix in _OUTPUT_SUFFIXES:
        if name.lower().endswith(suffix):
            name = name[: -len(suffix)]
            break

    if not name:
        raise ExtractionError("输出文件名不能为空")

    directory = path.parent
    return directory / name, directory


def _human_size(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024:
            return f"{num_bytes:.1f}{unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f}TB"
