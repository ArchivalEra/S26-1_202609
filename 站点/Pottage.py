#!/usr/bin/env python3
"""Pottage.py — S26-1 /machine/ 离线同步脚本（仅依赖 Birthright 识别码 + zstd 固实包）。

每次运行：
1. 先缓存本地同级目录 Birthright.html 的识别码（若存在），随后无论如何都会抓取一次远端 Birthright.html；
   任何网络异常或非 200 响应一律报错 fetch failed 并退出。
2. 比对缓存识别码与新抓识别码：
   - 一致且子目录「S26-1课程知识库Pottage载体」存在：刷新同级 Birthright.html，不下载大包；
   - 缺失或变化：下载 Pottage.tar.zst，删除子目录「S26-1课程知识库Pottage载体」，
     写入新版同级 Birthright.html，并解压 Pottage.tar.zst 为该子目录。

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
HTTP_TIMEOUT = 10
CHUNK_BYTES = 16384
DEFAULT_RETRIES = 5
DEFAULT_RETRY_BACKOFF = 0.3
MAX_RETRY_BACKOFF = 2.0
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
RETRYABLE_HTTP_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})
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


def _decode_gzip(headers: dict[str, str], body: bytes) -> bytes:
    if headers.get("content-encoding", "").lower() == "gzip":
        return gzip.decompress(body)
    return body


def _build_request(
    url: str,
    *,
    accept_encoding: str,
    user_agent: str,
    extra_headers: dict[str, str] | None = None,
) -> urllib.request.Request:
    """Build an HTTP GET request with standard cache-bypass and User-Agent headers."""
    headers = {
        "Accept-Encoding": accept_encoding,
        "Cache-Control": "no-cache",
        "User-Agent": user_agent or DEFAULT_USER_AGENT,
    }
    if extra_headers:
        headers.update(extra_headers)
    return urllib.request.Request(encode_url(url), headers=headers)


def _retry_sleep_seconds(
    attempt: int,
    backoff: float,
    retry_after: str | None = None,
) -> float:
    """Compute retry delay in seconds, honoring numeric Retry-After when present."""
    if retry_after:
        try:
            delay = float(retry_after.strip())
            if delay >= 0:
                return min(delay, 10.0)
        except ValueError:
            pass
    return min(max(0.0, backoff) * (2**attempt), MAX_RETRY_BACKOFF)


def _run_with_retry(
    url: str,
    retries: int,
    backoff: float,
    action: Callable[[], _T],
) -> _T:
    """Execute an HTTP operation with retries on transient network and HTTP errors."""
    attempts = max(1, retries)
    last_exc: Exception | None = None
    last_msg: str | None = None
    for attempt in range(attempts):
        retry_after: str | None = None
        try:
            return action()
        except urllib.error.HTTPError as exc:
            msg = f"fetch failed: HTTP {exc.code} ({url})"
            if exc.code not in RETRYABLE_HTTP_CODES:
                raise FetchFailedError(msg) from exc
            last_exc = exc
            last_msg = msg
            if exc.headers:
                retry_after = exc.headers.get("Retry-After")
        except (
            OSError,
            urllib.error.URLError,
            http.client.HTTPException,
            gzip.BadGzipFile,
            zlib.error,
            EOFError,
        ) as exc:
            last_exc = exc
            last_msg = f"fetch failed: {url} ({exc})"

        if attempt + 1 < attempts:
            delay = _retry_sleep_seconds(attempt, backoff, retry_after)
            log(f"[Pottage] 请求失败，{delay:.1f}s 后第 {attempt + 2}/{attempts} 次重试：{last_msg}")
            if delay > 0:
                time.sleep(delay)

    raise FetchFailedError(last_msg or f"fetch failed: {url}") from last_exc


def fetch_birthright_bytes(
    url: str,
    retries: int = DEFAULT_RETRIES,
    backoff: float = DEFAULT_RETRY_BACKOFF,
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: float = HTTP_TIMEOUT,
) -> bytes:
    """Fetch Birthright.html bytes; raise FetchFailedError on any network or HTTP error."""
    req = _build_request(url, accept_encoding="gzip", user_agent=user_agent)

    def _fetch() -> bytes:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                if resp.status in RETRYABLE_HTTP_CODES:
                    raise urllib.error.HTTPError(
                        url, resp.status, f"HTTP {resp.status}", resp.headers, None
                    )
                raise FetchFailedError(f"fetch failed: HTTP {resp.status} ({url})")
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return _decode_gzip(resp_headers, resp.read())

    return _run_with_retry(url, retries, backoff, _fetch)


def _resolve_resume_mode(
    resp: http.client.HTTPResponse,
    existing: int,
    dest: Path,
) -> tuple[str, int, int]:
    """Determine file open mode ('wb'/'ab'), starting offset, and total size."""
    if resp.status == 206 and existing > 0:
        cr_match = _CONTENT_RANGE_RE.match(resp.headers.get("Content-Range", "").strip())
        if not cr_match or int(cr_match.group(1)) != existing:
            dest.unlink(missing_ok=True)
            raise OSError(f"unexpected Content-Range for offset {existing}: {resp.headers.get('Content-Range')}")
        total_str = cr_match.group(3)
        if total_str != "*":
            total = int(total_str)
        else:
            cl = int(resp.headers.get("Content-Length") or 0)
            total = existing + cl if cl > 0 else 0
        return "ab", existing, total
    total = int(resp.headers.get("Content-Length") or 0)
    return "wb", 0, total


def download_to_file(
    url: str,
    dest: Path,
    retries: int = DEFAULT_RETRIES,
    backoff: float = DEFAULT_RETRY_BACKOFF,
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: float = HTTP_TIMEOUT,
) -> int:
    """Stream Pottage.tar.zst to local file with Range resume and retries."""
    state: dict[str, str | None] = {"etag": None}

    def _download() -> int:
        existing = dest.stat().st_size if dest.exists() else 0
        extra: dict[str, str] = {}
        if existing > 0:
            extra["Range"] = f"bytes={existing}-"
            if state["etag"]:
                extra["If-Range"] = state["etag"]
        req = _build_request(
            url,
            accept_encoding="identity",
            user_agent=user_agent,
            extra_headers=extra,
        )
        try:
            resp_ctx = urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and existing > 0:
                dest.unlink(missing_ok=True)
                state["etag"] = None
                raise OSError("HTTP 416 range mismatch, restarting download") from exc
            raise

        with resp_ctx as resp:
            if resp.status not in (200, 206):
                if resp.status in RETRYABLE_HTTP_CODES:
                    raise urllib.error.HTTPError(
                        url, resp.status, f"HTTP {resp.status}", resp.headers, None
                    )
                raise FetchFailedError(f"fetch failed: HTTP {resp.status} ({url})")
            if resp.headers.get("ETag"):
                state["etag"] = resp.headers.get("ETag")
            mode, received, total = _resolve_resume_mode(resp, existing, dest)
            total_mb = f"{total / 1024 / 1024:.2f} MB" if total else "未知大小"
            if mode == "ab":
                log(f"[Pottage] 断点续传（{received / 1024 / 1024:.2f} / {total_mb}）...")
            else:
                log(f"[Pottage] 已连接，开始下载（{total_mb}）...")

            next_bytes_report = received + 128 * 1024
            last_report_at = time.monotonic()
            with dest.open(mode) as fh:
                while chunk := resp.read(CHUNK_BYTES):
                    fh.write(chunk)
                    received += len(chunk)
                    now = time.monotonic()
                    if received >= next_bytes_report or (now - last_report_at >= 2.0):
                        pct = f" ({received * 100 // total}%)" if total else ""
                        log(f"[Pottage] 已下载 {received / 1024 / 1024:.2f} MB{pct}...")
                        next_bytes_report = received + 128 * 1024
                        last_report_at = now
            if total > 0 and received != total:
                raise http.client.IncompleteRead(b"", max(0, total - received))
            return received

    try:
        return _run_with_retry(url, retries, backoff, _download)
    except Exception:
        dest.unlink(missing_ok=True)
        raise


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
        help=f"网络或临时 HTTP 异常时的最大尝试次数（默认 {DEFAULT_RETRIES}）",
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
        help=f"单次连接/读取超时秒数（默认 {HTTP_TIMEOUT}）",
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
            timeout=max(1.0, args.timeout),
        )
    except FetchFailedError as exc:
        print(f"[Pottage] {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
