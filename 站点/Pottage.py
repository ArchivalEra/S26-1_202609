#!/usr/bin/env python3
"""Pottage.py — S26-1 /machine/ offline mirror crawler anchored on Birthright ETag.

For agents without webfetch (read-only local filesystem):
crawls Birthright.html and all referenced /machine/ JSON pages, continuation
pieces, section slices, and symbol packs into a local directory while keeping
Birthright's navigation tree intact with relative local paths.

Updates are manual and anchored strictly on Birthright.html's ETag:
if the ETag is unchanged, nothing is fetched; if it changed, the existing
output folder is wiped and re-crawled cleanly with zero stale cache.

License: AGPL-3.0-only (S26-1_202609)
"""
from __future__ import annotations

import argparse
import gzip
import http.client
import json
import os
import posixpath
import re
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

DEFAULT_BIRTHRIGHT_URL = "https://isui.ren/repo/S26-1_202609/machine/Birthright.html"
DEFAULT_OUTPUT_DIR = "pottage"
ETAG_FILENAME = ".etag"
DEFAULT_WORKERS = 8
HTTP_TIMEOUT = 20

_PRE_RE = re.compile(r"<pre>([\s\S]*?)</pre>")
_CONT_RE = re.compile(r"(?:\n\n)?剩余见(https?://[^\s<>\"]+)$")
_HASH_RE = re.compile(
    r'<meta\s+name=["\']machine-hash["\']\s+content=["\']([0-9a-fA-F]+)["\']',
    re.IGNORECASE,
)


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
    rel = posixpath.normpath(t_path[len(b_path):])
    if not rel or rel == "." or rel.startswith(("/", "..")):
        raise ValueError(f"Unsafe relative path from URL: {url}")
    return rel


def safe_dest(root: Path, rel: str) -> Path:
    """Resolve destination path and ensure it remains inside root."""
    root_resolved = root.resolve()
    dest = (root_resolved / rel).resolve()
    if dest != root_resolved and root_resolved not in dest.parents:
        raise ValueError(f"Path escapes output directory: {rel}")
    return dest


def _decode_gzip(headers: dict[str, str], body: bytes) -> bytes:
    if headers.get("content-encoding", "").lower() == "gzip":
        return gzip.decompress(body)
    return body


def _make_connection(scheme: str, netloc: str) -> http.client.HTTPConnection:
    if scheme == "https":
        return http.client.HTTPSConnection(netloc, timeout=HTTP_TIMEOUT)
    if scheme == "http":
        return http.client.HTTPConnection(netloc, timeout=HTTP_TIMEOUT)
    raise ValueError(f"Unsupported URL scheme: {scheme}")


class HttpPool:
    """Thread-safe HTTP/1.1 keep-alive pool with proxy fallback."""

    def __init__(self) -> None:
        self._local = threading.local()
        self._proxies = urllib.request.getproxies()

    def _use_urllib(self, scheme: str, host: str) -> bool:
        has_proxy = bool(self._proxies.get(scheme) or self._proxies.get("all"))
        return has_proxy and not urllib.request.proxy_bypass(host)

    def _get_conn(self, scheme: str, netloc: str) -> http.client.HTTPConnection:
        conns: dict[tuple[str, str], http.client.HTTPConnection] = getattr(
            self._local, "conns", {}
        )
        self._local.conns = conns
        key = (scheme, netloc)
        conn = conns.get(key)
        if conn is None:
            conn = _make_connection(scheme, netloc)
            conns[key] = conn
        return conn

    def _drop_conn(self, scheme: str, netloc: str) -> None:
        conns: dict[tuple[str, str], http.client.HTTPConnection] = getattr(
            self._local, "conns", {}
        )
        conn = conns.pop((scheme, netloc), None)
        if conn is not None:
            conn.close()

    def _request_direct(
        self, url: str, headers: dict[str, str]
    ) -> tuple[int, dict[str, str], bytes]:
        parts = urlsplit(encode_url(url))
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        req_headers = {"Accept-Encoding": "gzip", "Connection": "keep-alive", **headers}
        conn = self._get_conn(parts.scheme, parts.netloc)
        try:
            conn.request("GET", target, headers=req_headers)
            resp = conn.getresponse()
            body = resp.read()
        except (http.client.HTTPException, OSError):
            self._drop_conn(parts.scheme, parts.netloc)
            raise
        resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        if resp_headers.get("connection", "").lower() == "close":
            self._drop_conn(parts.scheme, parts.netloc)
        return resp.status, resp_headers, _decode_gzip(resp_headers, body)

    def _request_urllib(
        self, url: str, headers: dict[str, str]
    ) -> tuple[int, dict[str, str], bytes]:
        req = urllib.request.Request(
            encode_url(url),
            headers={"Accept-Encoding": "gzip", **headers},
        )
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, resp_headers, _decode_gzip(resp_headers, resp.read())
        except urllib.error.HTTPError as exc:
            resp_headers = {k.lower(): v for k, v in exc.headers.items()}
            return exc.code, resp_headers, exc.read()

    def fetch(
        self, url: str, headers: dict[str, str] | None = None, retries: int = 3
    ) -> tuple[int, dict[str, str], bytes]:
        """Fetch URL following redirects with retry on transient network errors."""
        req_headers = dict(headers or {})
        cur_url = url
        for _ in range(5):
            status, resp_headers, body = self._fetch_with_retry(cur_url, req_headers, retries)
            if status in (301, 302, 303, 307, 308) and "location" in resp_headers:
                cur_url = urljoin(encode_url(cur_url), resp_headers["location"])
                continue
            return status, resp_headers, body
        raise RuntimeError(f"Too many redirects: {url}")

    def _fetch_with_retry(
        self, url: str, headers: dict[str, str], retries: int
    ) -> tuple[int, dict[str, str], bytes]:
        parts = urlsplit(url)
        scheme = parts.scheme
        host = parts.hostname or ""
        last_err: Exception | None = None
        for attempt in range(retries):
            try:
                if self._use_urllib(scheme, host):
                    return self._request_urllib(url, headers)
                return self._request_direct(url, headers)
            except (http.client.HTTPException, OSError, urllib.error.URLError) as exc:
                last_err = exc
                if attempt + 1 < retries:
                    time.sleep(0.25 * (attempt + 1))
        raise RuntimeError(f"Failed to fetch {url}: {last_err}") from last_err


def extract_machine_hash(html_bytes: bytes) -> str | None:
    """Extract embedded machine-hash digest from Birthright.html head if present."""
    text = html_bytes[:4096].decode("utf-8", errors="ignore")
    match = _HASH_RE.search(text)
    return match.group(1).lower() if match else None


def read_saved_state(out_dir: Path) -> dict[str, str]:
    """Read saved Birthright ETag and embedded digest from output directory."""
    etag_path = out_dir / ETAG_FILENAME
    if not etag_path.is_file():
        return {}
    raw = etag_path.read_text(encoding="utf-8").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return {k: str(v) for k, v in data.items() if v}
    except ValueError:
        pass
    return {"etag": raw}


def check_birthright(
    pool: HttpPool, birthright_url: str, saved_state: dict[str, str]
) -> tuple[bool, dict[str, str], bytes | None]:
    """Check Birthright.html ETag / embedded digest; return (changed, remote_state, html_bytes)."""
    saved_etag = saved_state.get("etag")
    saved_digest = saved_state.get("digest")
    headers = {"Cache-Control": "no-cache"}
    if saved_etag:
        headers["If-None-Match"] = saved_etag
    status, resp_headers, body = pool.fetch(birthright_url, headers=headers)
    remote_etag = (resp_headers.get("etag") or "").strip() or None
    if status == 304:
        return False, saved_state, None
    if status != 200:
        raise RuntimeError(f"HTTP {status} fetching {birthright_url}")
    remote_digest = extract_machine_hash(body)
    remote_state = {k: v for k, v in (("etag", remote_etag), ("digest", remote_digest)) if v}
    if saved_etag and remote_etag and remote_etag == saved_etag:
        return False, remote_state, None
    if not remote_etag and saved_digest and remote_digest and remote_digest == saved_digest:
        return False, remote_state, None
    return True, remote_state, body


def extract_birthright_urls(html_text: str, base_url: str) -> list[str]:
    """Extract unique /machine/ page JSON URLs from Birthright.html <pre> tree."""
    match = _PRE_RE.search(html_text)
    if not match:
        raise ValueError("Birthright.html missing <pre> navigation tree")
    base_esc = re.escape(base_url.rstrip("/") + "/")
    pattern = re.compile(rf"{base_esc}[^\s<>\"']+\.json")
    seen: dict[str, None] = {}
    for hit in pattern.findall(match.group(1)):
        seen.setdefault(hit, None)
    if not seen:
        raise ValueError("No page mirror URLs found in Birthright.html")
    return list(seen.keys())


def rewrite_birthright_html(
    html_text: str, base_url: str, state: dict[str, str]
) -> str:
    """Rewrite Birthright.html JSON links from remote base_url to local relative paths."""
    base_prefix = base_url.rstrip("/") + "/"
    base_esc = re.escape(base_prefix)
    rewritten = re.sub(rf"{base_esc}([^\s<>\"']+\.json)", r"\1", html_text)
    tag = state.get("etag") or state.get("digest") or "none"
    banner = (
        f"<!-- Pottage local mirror | source: {birthright_label(base_prefix)} "
        f"| tag: {tag} -->\n"
    )
    return banner + rewritten


def birthright_label(base_prefix: str) -> str:
    """Return canonical Birthright URL for local HTML banner."""
    return base_prefix + "Birthright.html"


def rewrite_continuation_body(
    body: str, rel_path: str, base_url: str
) -> tuple[str, str | None]:
    """Extract trailing 剩余见 URL and rewrite it to a local relative path."""
    match = _CONT_RE.search(body)
    if not match:
        return body, None
    next_url = match.group(1)
    next_rel = url_to_rel(next_url, base_url)
    rel_link = posixpath.relpath(next_rel, posixpath.dirname(rel_path) or ".")
    new_body = body[: match.start(1)] + rel_link
    return new_body, next_url


def rewrite_symbols_index(payload: dict, base_url: str) -> tuple[dict, list[str]]:
    """Collect symbol pack URLs and rewrite their URLs to local relative paths."""
    pack_urls: list[str] = []
    packs = payload.get("packs")
    if isinstance(packs, dict):
        for info in packs.values():
            if not isinstance(info, dict):
                continue
            url = info.get("url")
            if isinstance(url, str) and url:
                pack_urls.append(url)
                info["url"] = url_to_rel(url, base_url)
    return payload, pack_urls


def write_text_file(root: Path, rel: str, text: str) -> None:
    """Write UTF-8 text atomically inside root."""
    dest = safe_dest(root, rel)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")


def write_json_file(root: Path, rel: str, payload: object, compact: bool = True) -> None:
    """Serialize JSON payload cleanly inside root."""
    if compact:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    else:
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    write_text_file(root, rel, text)


def _fetch_json(
    pool: HttpPool, url: str, allow_404: bool = False
) -> dict | list | None:
    status, _, raw = pool.fetch(url, headers={"Cache-Control": "no-cache"})
    if status == 404 and allow_404:
        return None
    if status != 200:
        raise RuntimeError(f"HTTP {status} fetching {url}")
    return json.loads(raw.decode("utf-8"))


def _crawl_piece_chain(
    pool: HttpPool, first_url: str, base_url: str, staging: Path
) -> int:
    """Download a JSON mirror/section file and follow any 剩余见 continuation chain."""
    count = 0
    cur_url: str | None = first_url
    seen: set[str] = set()
    while cur_url and cur_url not in seen:
        seen.add(cur_url)
        rel = url_to_rel(cur_url, base_url)
        payload = _fetch_json(pool, cur_url)
        if not isinstance(payload, dict):
            write_json_file(staging, rel, payload)
            return count + 1
        body = payload.get("body")
        next_url: str | None = None
        if isinstance(body, str):
            new_body, next_url = rewrite_continuation_body(body, rel, base_url)
            payload["body"] = new_body
        write_json_file(staging, rel, payload)
        count += 1
        cur_url = next_url
    return count


def _crawl_sections(
    pool: HttpPool, stem_url: str, base_url: str, staging: Path
) -> int:
    """Download <stem>/_index.json (if present) and every section piece."""
    index_url = f"{stem_url}/_index.json"
    idx_payload = _fetch_json(pool, index_url, allow_404=True)
    if not isinstance(idx_payload, dict):
        return 0
    write_json_file(staging, url_to_rel(index_url, base_url), idx_payload)
    count = 1
    for sec in idx_payload.get("sections", []):
        if not isinstance(sec, dict) or not sec.get("file"):
            continue
        sec_url = f"{stem_url}/{sec['file']}"
        count += _crawl_piece_chain(pool, sec_url, base_url, staging)
    return count


def _crawl_page_bundle(
    pool: HttpPool, page_url: str, base_url: str, staging: Path, with_sections: bool
) -> int:
    """Download one page mirror, its piece chain, and optionally its section slices."""
    count = _crawl_piece_chain(pool, page_url, base_url, staging)
    if with_sections:
        stem_url = page_url[: -len(".json")]
        count += _crawl_sections(pool, stem_url, base_url, staging)
    return count


def _crawl_symbols(pool: HttpPool, base_url: str, staging: Path) -> int:
    """Download symbols/index.json and all symbol pack JSON files."""
    sym_index_url = base_url.rstrip("/") + "/symbols/index.json"
    payload = _fetch_json(pool, sym_index_url)
    if not isinstance(payload, dict):
        raise TypeError("Invalid symbols/index.json")
    rewritten, pack_urls = rewrite_symbols_index(payload, base_url)
    write_json_file(staging, "symbols/index.json", rewritten, compact=False)
    count = 1
    for pack_url in pack_urls:
        pack_data = _fetch_json(pool, pack_url)
        write_json_file(staging, url_to_rel(pack_url, base_url), pack_data, compact=False)
        count += 1
    return count


def crawl_into_staging(
    pool: HttpPool,
    birthright_url: str,
    html_bytes: bytes,
    state: dict[str, str],
    staging: Path,
    workers: int,
    with_sections: bool,
) -> tuple[int, int]:
    """Crawl entire /machine/ tree into clean staging directory."""
    base_url = base_url_of(birthright_url)
    html_text = html_bytes.decode("utf-8")
    page_urls = extract_birthright_urls(html_text, base_url)

    write_text_file(
        staging,
        "Birthright.html",
        rewrite_birthright_html(html_text, base_url, state),
    )
    total_files = 1 + _crawl_symbols(pool, base_url, staging)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = [
            executor.submit(
                _crawl_page_bundle, pool, page_url, base_url, staging, with_sections
            )
            for page_url in page_urls
        ]
        for fut in as_completed(futures):
            total_files += fut.result()

    if state:
        write_json_file(staging, ETAG_FILENAME, state)
    return len(page_urls), total_files


def ensure_safe_target(out_dir: Path, force: bool) -> None:
    """Refuse wiping dangerous directories or non-pottage folders unless forced."""
    resolved = out_dir.resolve()
    cwd = Path.cwd().resolve()
    home = Path.home().resolve()
    if resolved in (Path(resolved.anchor), home, cwd):
        raise ValueError(f"Refusing to wipe unsafe target directory: {resolved}")
    if (resolved / ".git").exists():
        raise ValueError(f"Refusing to wipe git repository: {resolved}")
    if resolved.exists() and not resolved.is_dir():
        raise ValueError(f"Target path exists and is not a directory: {resolved}")
    if not resolved.exists():
        return
    has_entries = any(resolved.iterdir())
    if has_entries and not (resolved / ETAG_FILENAME).is_file() and not force:
        raise ValueError(
            f"Target directory {resolved} is non-empty without {ETAG_FILENAME}; "
            "pass --force to replace it"
        )


def replace_output_dir(staging: Path, out_dir: Path) -> None:
    """Delete old output folder completely and swap in freshly crawled staging folder."""
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    os.replace(staging, out_dir)


def _fmt_tag(state: dict[str, str]) -> str:
    return state.get("etag") or state.get("digest") or "无"


def run_check(pool: HttpPool, url: str, out_dir: Path, exit_code: bool) -> int:
    """Check whether remote Birthright.html ETag/digest differs from local folder."""
    saved = read_saved_state(out_dir) if out_dir.exists() else {}
    changed, remote, _ = check_birthright(pool, url, saved)
    if not changed:
        print(f"[Pottage] 未更新（Birthright 标识={_fmt_tag(remote)}）")
        return 0
    print(f"[Pottage] 检测到更新（本地={_fmt_tag(saved)} → 远端={_fmt_tag(remote)}）")
    return 2 if exit_code else 0


def run_sync(args: argparse.Namespace) -> int:
    """Sync local folder from Birthright.html only when ETag/digest changed or forced."""
    out_dir = Path(args.dir).resolve()
    ensure_safe_target(out_dir, args.force)
    pool = HttpPool()
    saved = {} if args.force else read_saved_state(out_dir)
    changed, remote, html_bytes = check_birthright(pool, args.url, saved)
    if not changed or html_bytes is None:
        print(f"[Pottage] 跳过拉取：Birthright 标识未变（{_fmt_tag(remote)}）→ {out_dir}")
        return 0

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".pottage-staging-", dir=out_dir.parent))
    try:
        pages, files = crawl_into_staging(
            pool,
            args.url,
            html_bytes,
            remote,
            staging,
            args.workers,
            not args.no_sections,
        )
        replace_output_dir(staging, out_dir)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    print(
        f"[Pottage] 已删旧重拉 {pages} 页 / {files} 份文件"
        f"（标识={_fmt_tag(remote)}）→ {out_dir}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for Pottage.py."""
    parser = argparse.ArgumentParser(
        prog="Pottage.py",
        description="爬取 S26-1 Birthright 全站镜像到本地目录，按 Birthright ETag 判定全量重拉。",
    )
    parser.add_argument(
        "action",
        nargs="?",
        default="update",
        choices=("update", "check"),
        help="update（默认）：比对 Birthright ETag 并按需删目录重拉；check：仅检查 ETag",
    )
    parser.add_argument(
        "-d", "--dir", default=DEFAULT_OUTPUT_DIR, help=f"本地输出目录（默认 {DEFAULT_OUTPUT_DIR}）"
    )
    parser.add_argument(
        "-u", "--url", default=DEFAULT_BIRTHRIGHT_URL, help="Birthright.html 入口 URL"
    )
    parser.add_argument("-f", "--force", action="store_true", help="忽略本地 ETag 强制删目录重拉")
    parser.add_argument(
        "-j", "--workers", type=int, default=DEFAULT_WORKERS, help=f"并发线程数（默认 {DEFAULT_WORKERS}）"
    )
    parser.add_argument(
        "--no-sections", action="store_true", help="仅拉整页与符号包，不拉 _index.json 与小节切片"
    )
    parser.add_argument(
        "--exit-code", action="store_true", help="check 模式下检测到更新时返回退出码 2"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.action == "check":
        return run_check(HttpPool(), args.url, Path(args.dir).resolve(), args.exit_code)
    return run_sync(args)


if __name__ == "__main__":
    sys.exit(main())
