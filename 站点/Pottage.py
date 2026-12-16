#!/usr/bin/env python3
"""Pottage.py — S26-1 /machine/ 离线同步脚本（仅依赖 Birthright 识别码 + zstd 固实包）。

每次运行：
1. 先缓存本地同级目录 Birthright.html 的识别码（若存在），随后无论如何都会抓取一次远端 Birthright.html；
   任何网络异常或非 200 响应一律报错 fetch failed 并退出。
2. 比对缓存识别码与新抓识别码：
   - 一致且子目录「S26-1课程知识库Pottage载体」存在：刷新同级 Birthright.html，不下载大包；
   - 缺失或变化：下载 Pottage.tar.zst，删除子目录「S26-1课程知识库Pottage载体」，
     写入新版同级 Birthright.html，并解压 Pottage.tar.zst 为该子目录。

弱网策略（单连接，不做多线程分片——整包仅 ~1.5 MB，瓶颈是链路停滞而非并发）：
- 连接/读取 3 秒无数据即判定停滞，立刻断开重连，并用 Range 从断点续传；
- 只有「连续无进展」的失败才计入 --retries 上限，只要有新字节到账就清零重计。

License: AGPL-3.0-only (S26-1_202609)
"""
from __future__ import annotations

import argparse
import gzip
import http.client
import importlib
import io
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TypeVar
from urllib.parse import quote, unquote, urlsplit, urlunsplit

DEFAULT_BIRTHRIGHT_URL = "https://isui.ren/repo/S26-1_202609/machine/Birthright.html"
CANONICAL_MACHINE_BASE = "https://isui.ren/repo/S26-1_202609/machine/"
CARRIER_DIR_NAME = "S26-1课程知识库Pottage载体"
ARCHIVE_NAME = "Pottage.tar.zst"
HTTP_TIMEOUT = 3.0  # 单次连接/读取停滞超时：超过即断开重连续传
CHUNK_BYTES = 64 * 1024
DEFAULT_RETRIES = 10  # 连续无进展失败上限；有新字节到账即清零
RETRY_DELAY = 0.3
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
RETRYABLE_HTTP_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})
TRANSIENT_ERRORS = (OSError, http.client.HTTPException, zlib.error, EOFError)
_T = TypeVar("_T")

_PRE_RE = re.compile(r"<pre>([\s\S]*?)</pre>")
_CONT_RE = re.compile(r"(?:\n\n)?剩余见(https?://[^\s<>\"]+)$")
_HASH_RE = re.compile(
    r'<meta\s+name=["\']machine-hash["\']\s+content=["\']([0-9a-fA-F]+)["\']',
    re.IGNORECASE,
)
_CONTENT_RANGE_RE = re.compile(r"^bytes\s+(\d+)-(\d+)/(\d+|\*)$", re.IGNORECASE)


class FetchFailedError(RuntimeError):
    """Raised when any network fetch fails."""


def log(msg: str) -> None:
    """Print status immediately without stdout buffering."""
    print(msg, flush=True)


def encode_url(url: str) -> str:
    """Percent-encode non-ASCII path segments once without double-encoding."""
    parts = urlsplit(url)
    path = quote(unquote(parts.path), safe="/:@!$&'()*+,;=-._~")
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ""))


def base_url_of(birthright_url: str) -> str:
    """Derive the /machine/ base URL ending with a slash."""
    parts = urlsplit(birthright_url)
    parent = parts.path.rsplit("/", 1)[0] + "/"
    return urlunsplit((parts.scheme, parts.netloc, parent, "", ""))


def url_to_rel(url: str, base_url: str) -> str:
    """Convert an absolute URL under base_url to a safe UTF-8 relative path."""
    target = urlsplit(url)
    base = urlsplit(base_url)
    if (target.scheme, target.netloc) != (base.scheme, base.netloc):
        raise ValueError(f"URL outside base host: {url}")
    t_path = unquote(target.path)
    b_path = unquote(base.path)
    if not t_path.startswith(b_path):
        raise ValueError(f"URL outside base path {b_path}: {url}")
    rel = posixpath.normpath(t_path[len(b_path) :])
    if not rel or rel == "." or rel.startswith(("/", "..")):
        raise ValueError(f"Unsafe relative path from URL: {url}")
    return rel


def safe_dest(root: Path, rel: str) -> Path:
    """Resolve destination path and ensure it remains inside root."""
    if "\\" in rel or rel.startswith("/") or ":" in rel.split("/")[0]:
        raise ValueError(f"Unsafe archive path: {rel}")
    norm = posixpath.normpath(rel)
    if not norm or norm == "." or norm.startswith(".."):
        raise ValueError(f"Unsafe archive path: {rel}")
    root_resolved = root.resolve()
    dest = (root_resolved / norm).resolve()
    if dest != root_resolved and root_resolved not in dest.parents:
        raise ValueError(f"Path escapes output directory: {rel}")
    return dest


# ---------------------------------------------------------------- 网络层


def _mb(n: int) -> str:
    return f"{n / 1024 / 1024:.2f} MB"


def _describe(exc: BaseException) -> str:
    """Short human-readable reason for a transient failure."""
    reason = getattr(exc, "reason", None) if isinstance(exc, urllib.error.URLError) else None
    if isinstance(exc, TimeoutError) or isinstance(reason, TimeoutError):
        return "停滞超时"
    if isinstance(exc, http.client.IncompleteRead):
        return f"连接中断（缺 {exc.expected} 字节）"
    return f"{type(exc).__name__}: {reason or exc}"


def _open(
    url: str, *, user_agent: str, timeout: float, headers: dict[str, str]
) -> http.client.HTTPResponse:
    """Open a GET request; `timeout` bounds connect and every single socket read."""
    req = urllib.request.Request(
        encode_url(url),
        headers={
            "Cache-Control": "no-cache",
            "User-Agent": user_agent or DEFAULT_USER_AGENT,
            **headers,
        },
    )
    return urllib.request.urlopen(req, timeout=timeout)


def _retry_loop(
    url: str,
    retries: int,
    attempt: Callable[[], _T],
    progressed: Callable[[], bool] = lambda: False,
) -> _T:
    """Run `attempt` until success; only consecutive no-progress failures count toward `retries`."""
    limit = max(1, retries)
    failures = 0
    while True:
        try:
            return attempt()
        except urllib.error.HTTPError as exc:  # 须先于 OSError：HTTPError 是其子类
            exc.close()
            if exc.code not in RETRYABLE_HTTP_CODES:
                raise FetchFailedError(f"fetch failed: HTTP {exc.code} ({url})") from exc
            reason = f"HTTP {exc.code}"
        except TRANSIENT_ERRORS as exc:
            reason = _describe(exc)
        if progressed():
            failures = 0
            log(f"[Pottage] {reason}，立即从断点续传...")
            continue
        failures += 1
        if failures >= limit:
            raise FetchFailedError(f"fetch failed: {url}（{reason}，已连续失败 {limit} 次）")
        log(f"[Pottage] {reason}，第 {failures + 1}/{limit} 次重试...")
        time.sleep(RETRY_DELAY)


def fetch_birthright_bytes(
    url: str,
    retries: int = DEFAULT_RETRIES,
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: float = HTTP_TIMEOUT,
) -> bytes:
    """Fetch Birthright.html bytes; raise FetchFailedError on any network or HTTP error."""

    def attempt() -> bytes:
        with _open(
            url, user_agent=user_agent, timeout=timeout, headers={"Accept-Encoding": "gzip"}
        ) as resp:
            if resp.status != 200:
                raise FetchFailedError(f"fetch failed: HTTP {resp.status} ({url})")
            body = resp.read()
            if (resp.headers.get("Content-Encoding") or "").lower() == "gzip":
                body = gzip.decompress(body)
            return body

    return _retry_loop(url, retries, attempt)


class _Progress:
    """Log download progress in 10% steps (or every 256 KB when size is unknown)."""

    def __init__(self) -> None:
        self.total = 0
        self.next_mark = 0

    def _schedule(self, received: int) -> None:
        if self.total:
            step = received * 10 // self.total + 1
            self.next_mark = (step * self.total + 9) // 10
        else:
            self.next_mark = received + 256 * 1024

    def reset(self, received: int, total: int) -> None:
        self.total = total
        self._schedule(received)

    def update(self, received: int) -> None:
        if received < self.next_mark:
            return
        if self.total:
            log(f"[Pottage] 已下载 {_mb(received)} / {_mb(self.total)}（{received * 100 // self.total}%）")
        else:
            log(f"[Pottage] 已下载 {_mb(received)}")
        self._schedule(received)


class _ArchiveDownload:
    """One resumable download: each attempt continues from the current size of `dest`."""

    def __init__(self, url: str, dest: Path, user_agent: str, timeout: float) -> None:
        self.url, self.dest, self.user_agent, self.timeout = url, dest, user_agent, timeout
        self.validator: str | None = None  # ETag / Last-Modified，用于 If-Range 防拼接错版
        self.got = 0  # 本次尝试新到账字节数，>0 即视为有进展
        self.progress = _Progress()

    def _restart(self, reason: str) -> ConnectionError:
        self.dest.unlink(missing_ok=True)
        self.validator = None
        return ConnectionError(f"{reason}，改为从头下载")

    def _connect(self, start: int) -> http.client.HTTPResponse:
        headers = {"Accept-Encoding": "identity"}
        if start:
            headers["Range"] = f"bytes={start}-"
            if self.validator:
                headers["If-Range"] = self.validator
        try:
            return _open(self.url, user_agent=self.user_agent, timeout=self.timeout, headers=headers)
        except urllib.error.HTTPError as exc:
            if exc.code != 416 or not start:
                raise
            exc.close()
            raise self._restart("HTTP 416 断点失效") from exc

    def _plan(self, resp: http.client.HTTPResponse, start: int) -> tuple[str, int, int]:
        """Return (file mode, resume offset, total size or 0) for this response."""
        length = int(resp.headers.get("Content-Length") or 0)
        if resp.status == 200:
            log(f"[Pottage] 已连接，开始下载（{_mb(length) if length else '未知大小'}）...")
            return "wb", 0, length
        if resp.status != 206 or not start:
            raise FetchFailedError(f"fetch failed: HTTP {resp.status} ({self.url})")
        cr = resp.headers.get("Content-Range", "").strip()
        m = _CONTENT_RANGE_RE.match(cr)
        if not m or int(m.group(1)) != start:
            raise self._restart(f"Content-Range 与断点 {start} 不符（{cr}）")
        total = int(m.group(3)) if m.group(3) != "*" else (start + length if length else 0)
        log(f"[Pottage] 断点续传：{_mb(start)} / {_mb(total) if total else '未知大小'}")
        return "ab", start, total

    def attempt(self) -> int:
        self.got = 0
        start = self.dest.stat().st_size if self.dest.exists() else 0
        with self._connect(start) as resp:
            mode, received, total = self._plan(resp, start)
            etag = resp.headers.get("ETag") or ""
            strong = etag and not etag.startswith("W/")
            self.validator = etag if strong else resp.headers.get("Last-Modified")
            self.progress.reset(received, total)
            with self.dest.open(mode) as fh:
                # read1：有多少收多少，停滞超时前到账的字节都已落盘，可续传
                while chunk := resp.read1(CHUNK_BYTES):
                    fh.write(chunk)
                    received += len(chunk)
                    self.got += len(chunk)
                    self.progress.update(received)
        if total and received != total:
            raise http.client.IncompleteRead(b"", max(0, total - received))
        return received


def download_to_file(
    url: str,
    dest: Path,
    retries: int = DEFAULT_RETRIES,
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: float = HTTP_TIMEOUT,
) -> int:
    """Stream Pottage.tar.zst to `dest`; on stall/disconnect reconnect and resume via Range."""
    job = _ArchiveDownload(url, dest, user_agent, timeout)
    try:
        return _retry_loop(url, retries, job.attempt, progressed=lambda: job.got > 0)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------- 解析与解包


def extract_machine_hash(html_bytes: bytes) -> str | None:
    """Extract embedded machine-hash identifier from Birthright.html head."""
    text = html_bytes[:4096].decode("utf-8", errors="ignore")
    match = _HASH_RE.search(text)
    return match.group(1).lower() if match else None


def count_birthright_pages(html_text: str, base_url: str) -> int:
    """Count unique /machine/ page JSON URLs listed in Birthright.html."""
    match = _PRE_RE.search(html_text)
    if not match:
        raise ValueError("Birthright.html missing <pre> navigation tree")
    prefixes = (base_url.rstrip("/") + "/", CANONICAL_MACHINE_BASE)
    found: set[str] = set()
    for prefix in prefixes:
        found.update(re.findall(rf"{re.escape(prefix)}[^\s<>\"']+\.json", match.group(1)))
    return len(found)


def rewrite_birthright_html(html_text: str, base_url: str) -> str:
    """Rewrite Birthright.html JSON links to point into CARRIER_DIR_NAME/."""
    base_prefix = base_url.rstrip("/") + "/"
    rewritten = html_text
    for prefix in (base_prefix, CANONICAL_MACHINE_BASE):
        rewritten = re.sub(
            rf"{re.escape(prefix)}([^\s<>\"']+\.json)",
            rf"{CARRIER_DIR_NAME}/\1",
            rewritten,
        )
    return rewritten


def _match_machine_rel(url: str, base_url: str) -> str | None:
    """Convert URL under base_url or canonical /machine/ base into a local relative path."""
    for candidate in (base_url, CANONICAL_MACHINE_BASE):
        try:
            return url_to_rel(url, candidate)
        except ValueError:
            continue
    return None


def _rewrite_symbols_payload(payload: dict, base_url: str) -> bytes:
    packs = payload.get("packs")
    if isinstance(packs, dict):
        for info in packs.values():
            if not isinstance(info, dict) or not isinstance(info.get("url"), str):
                continue
            mapped = _match_machine_rel(info["url"], base_url)
            if mapped:
                info["url"] = mapped
    return (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _rewrite_json_bytes(rel: str, raw: bytes, base_url: str) -> bytes:
    """Rewrite remote /machine/ links inside extracted JSON files to local relative paths."""
    prefixes = (base_url.rstrip("/") + "/", CANONICAL_MACHINE_BASE)
    if rel != "symbols/index.json" and not any(p.encode("utf-8") in raw for p in prefixes):
        return raw
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        return raw
    if rel == "symbols/index.json":
        return _rewrite_symbols_payload(payload, base_url)
    body = payload.get("body")
    match = _CONT_RE.search(body) if isinstance(body, str) else None
    next_rel = _match_machine_rel(match.group(1), base_url) if match else None
    if not match or not next_rel:
        return raw
    rel_link = posixpath.relpath(next_rel, posixpath.dirname(rel) or ".")
    payload["body"] = body[: match.start(1)] + rel_link
    return (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _import_optional(name: str):
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


@contextmanager
def _open_zst_stream(zst_path: Path) -> Iterator[io.BufferedReader]:
    """Open a readable binary stream of decompressed tar bytes from a .tar.zst file."""
    py_zstd = _import_optional("compression.zstd")
    if py_zstd is not None:
        with py_zstd.open(zst_path, "rb") as fh:
            yield fh
        return
    zstandard = _import_optional("zstandard")
    if zstandard is not None:
        with zst_path.open("rb") as raw_fh, zstandard.ZstdDecompressor().stream_reader(raw_fh) as sr:
            yield sr
        return
    zstd_bin = shutil.which("zstd")
    if zstd_bin:
        proc = subprocess.Popen(
            [zstd_bin, "-dc", str(zst_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proc.stdout is not None
        try:
            yield proc.stdout
        finally:
            proc.stdout.close()
            rc = proc.wait()
            err = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
            if rc != 0:
                raise RuntimeError(f"zstd decompress failed ({rc}): {err}")
        return
    node_bin = shutil.which("node")
    if node_bin:
        res = subprocess.run(
            [
                node_bin,
                "-e",
                "const fs=require('fs'),z=require('zlib');process.stdout.write(z.zstdDecompressSync(fs.readFileSync(process.argv[1])))",
                str(zst_path),
            ],
            capture_output=True,
        )
        if res.returncode == 0:
            yield io.BytesIO(res.stdout)
            return
    raise RuntimeError("需要 zstd 命令（或 Python 3.14+ / zstandard / Node 24+）以解压 Pottage.tar.zst")


def unpack_tar_zst_into_carrier(
    zst_path: Path, base_url: str, carrier_dir: Path
) -> int:
    """Delete carrier_dir if present and unpack Pottage.tar.zst into carrier_dir."""
    if carrier_dir.exists():
        shutil.rmtree(carrier_dir)
    carrier_dir.mkdir(parents=True, exist_ok=True)
    total_files = 0
    with _open_zst_stream(zst_path) as stream, tarfile.open(fileobj=stream, mode="r|*") as tf:
        for member in tf:
            if not member.isfile():
                continue
            rel = member.name.lstrip("./").replace("\\", "/")
            if not rel or rel in ("Birthright.html", "Pottage.py", ARCHIVE_NAME):
                continue
            dest = safe_dest(carrier_dir, rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            extracted = tf.extractfile(member)
            if extracted is None:
                continue
            data = extracted.read()
            if rel.endswith(".json"):
                data = _rewrite_json_bytes(rel, data, base_url)
            dest.write_bytes(data)
            total_files += 1
    return total_files


def sync_workspace(
    workspace: Path,
    url: str,
    retries: int = DEFAULT_RETRIES,
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: float = HTTP_TIMEOUT,
) -> int:
    """Cache local Birthright hash, always fetch remote Birthright, and sync carrier dir."""
    workspace.mkdir(parents=True, exist_ok=True)
    local_birthright = workspace / "Birthright.html"
    carrier_dir = workspace / CARRIER_DIR_NAME
    had_birthright = local_birthright.is_file()
    cached_hash = extract_machine_hash(local_birthright.read_bytes()) if had_birthright else None

    log(f"[Pottage] 检查 Birthright：{url}")
    remote_bytes = fetch_birthright_bytes(
        url, retries=retries, user_agent=user_agent, timeout=timeout
    )
    remote_hash = extract_machine_hash(remote_bytes)
    base_url = base_url_of(url)
    html_text = remote_bytes.decode("utf-8")
    rewritten_birthright = rewrite_birthright_html(html_text, base_url)

    if had_birthright and cached_hash and remote_hash and cached_hash == remote_hash:
        if carrier_dir.is_dir():
            local_birthright.write_text(rewritten_birthright, encoding="utf-8")
            log(f"[Pottage] 识别码未变（{remote_hash}），无需更新。")
            return 0
        log(f"[Pottage] 识别码未变（{remote_hash}），但缺少 {CARRIER_DIR_NAME}，准备下载解压...")
    elif not had_birthright:
        log(f"[Pottage] 同级未找到 Birthright.html，已抓取（识别码={remote_hash or '无'}），准备下载 {ARCHIVE_NAME}...")
    else:
        log(
            f"[Pottage] 识别码变化（{cached_hash or '无'} → {remote_hash or '无'}），"
            f"准备下载 {ARCHIVE_NAME} 并重建 {CARRIER_DIR_NAME}..."
        )

    page_count = count_birthright_pages(html_text, base_url)
    archive_url = base_url + ARCHIVE_NAME
    fd, tmp_name = tempfile.mkstemp(prefix=".pottage-dl-", suffix=".tar.zst", dir=workspace)
    os.close(fd)
    zst_tmp = Path(tmp_name)
    try:
        zst_bytes = download_to_file(
            archive_url,
            zst_tmp,
            retries=retries,
            user_agent=user_agent,
            timeout=timeout,
        )
        log(f"[Pottage] 下载完成（{zst_bytes / 1024 / 1024:.2f} MB），正在删除旧 {CARRIER_DIR_NAME} 并解压...")
        local_birthright.write_text(rewritten_birthright, encoding="utf-8")
        files = unpack_tar_zst_into_carrier(zst_tmp, base_url, carrier_dir)
    finally:
        zst_tmp.unlink(missing_ok=True)
    log(
        f"[Pottage] 完成：{page_count} 页 / {files} 份文件"
        f"（识别码={remote_hash or '无'}）→ {carrier_dir}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for Pottage.py."""
    parser = argparse.ArgumentParser(
        prog="Pottage.py",
        description=f"先缓存同级 Birthright.html 识别码再抓取比对，更新时重建 {CARRIER_DIR_NAME} 文件夹。",
    )
    parser.add_argument(
        "-d",
        "--dir",
        default=".",
        help="工作目录（默认当前目录，存放同级 Birthright.html 与载体子目录）",
    )
    parser.add_argument(
        "-u", "--url", default=DEFAULT_BIRTHRIGHT_URL, help="远端 Birthright.html URL"
    )
    parser.add_argument(
        "-r",
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"连续无进展失败的最大尝试次数，有新字节到账即清零（默认 {DEFAULT_RETRIES}）",
    )
    parser.add_argument(
        "--user-agent",
        default=DEFAULT_USER_AGENT,
        help="自定义 HTTP 请求 User-Agent",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=HTTP_TIMEOUT,
        help=f"连接/读取停滞超时秒数，超时即断开重连并断点续传（默认 {HTTP_TIMEOUT:g}）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return sync_workspace(
            Path(args.dir).resolve(),
            args.url,
            retries=args.retries,
            user_agent=args.user_agent,
            timeout=max(0.5, args.timeout),
        )
    except FetchFailedError as exc:
        print(f"[Pottage] {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
