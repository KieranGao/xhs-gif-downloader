"""笔记页面抓取与视频下载。

页面和视频共用一个带重试的 :class:`requests.Session`。小红书 CDN 对
明文 ``http`` 地址会返回 403，因此下载时优先把地址升级为 ``https``，
失败后再回退到原始地址。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterator, List

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

__all__ = ["DownloadError", "XhsClient"]

_LOGGER = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

_DEFAULT_HEADERS = {
    "User-Agent": _USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://www.xiaohongshu.com/",
}


class DownloadError(RuntimeError):
    """网络请求或文件写入失败。"""


class XhsClient:
    """带超时与重试的 HTTP 客户端。"""

    def __init__(self, timeout: float = 20.0, retries: int = 3) -> None:
        self.timeout = timeout
        retry = Retry(
            total=retries,
            connect=retries,
            read=retries,
            backoff_factor=0.5,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_maxsize=4)

        self._session = requests.Session()
        self._session.headers.update(_DEFAULT_HEADERS)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)

    def __enter__(self) -> "XhsClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._session.close()

    def fetch_page(self, url: str) -> str:
        """获取笔记页面 HTML。"""
        _LOGGER.debug("GET %s", url)
        try:
            response = self._session.get(url, timeout=self.timeout)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise DownloadError(f"获取笔记页面失败：{exc}") from exc
        return response.text

    def download(self, url: str, destination: Path) -> int:
        """下载视频到 ``destination``，返回字节数。"""
        errors: List[str] = []
        for candidate in _https_first(url):
            try:
                return self._download_once(candidate, destination)
            except (requests.RequestException, OSError) as exc:
                errors.append(f"{candidate.split('?')[0]}：{exc}")
                _LOGGER.debug("下载失败，尝试下一个地址：%s", exc)

        raise DownloadError("视频下载失败：" + "；".join(errors))

    def _download_once(self, url: str, destination: Path) -> int:
        with self._session.get(url, timeout=self.timeout, stream=True) as response:
            response.raise_for_status()
            expected = int(response.headers.get("Content-Length") or 0)
            written = 0
            with open(destination, "wb") as handle:
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    handle.write(chunk)
                    written += len(chunk)

        if written == 0:
            raise OSError("下载内容为空")
        if expected and written != expected:
            raise OSError(f"下载不完整，收到 {written}/{expected} 字节")
        _LOGGER.debug("已写入 %d 字节到 %s", written, destination)
        return written


def _https_first(url: str) -> Iterator[str]:
    if url.startswith("http://"):
        yield "https://" + url[len("http://"):]
    yield url
