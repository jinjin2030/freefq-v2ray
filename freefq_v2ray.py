#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
freefq-v2ray
============

抓取 https://freefq.com/v2ray/ 上最新一期"免费v2ray账号分享"文章，
进入文章页找到 32 位十六进制命名的节点文件（例如 16d1da125b440055a893e442ccc960b4.htm），
再把该文件正文抓下来，存成文本文件 freefq-v2ray.txt（每行一个节点链接）。

只依赖 Python 标准库，可直接在 GitHub Actions 里跑。

用法:
    python freefq_v2ray.py                # 输出 freefq-v2ray.txt
    python freefq_v2ray.py -o out.txt     # 指定输出文件名
    python freefq_v2ray.py --raw          # 额外保留整页正文（不清洗）
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import os
import re
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit, urlunsplit

BASE_URL = "https://freefq.com/v2ray/"
# 主站偶尔超时，按顺序换域名重试
HOST_CANDIDATES = ["freefq.com", "www.freefq.com"]

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

TIMEOUT = 30
RETRIES = 3

# 文章标题形如：免费v2ray账号分享2026年11月29日
TITLE_RE = re.compile(r"免费\s*v2ray\s*账号分享\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
# 节点文件：32 位十六进制 + .htm
NODE_FILE_RE = re.compile(r"[0-9a-fA-F]{32}\.html?", re.I)

HREF_RE = re.compile(r"""href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.I)
TITLE_ATTR_RE = re.compile(r"""title\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)

NODE_SCHEMES = (
    "ss", "ssr", "vmess", "vless", "trojan", "trojan-go",
    "hysteria", "hysteria2", "hy2", "tuic", "snell", "wireguard", "socks", "socks5",
)
NODE_RE = re.compile(
    r"(?:" + "|".join(re.escape(s) for s in NODE_SCHEMES) + r")://[^\s\"'<>\\]+",
    re.I,
)


# --------------------------------------------------------------------------- #
# 网络
# --------------------------------------------------------------------------- #
def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _swap_host(url: str, host: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, host, parts.path, parts.query, parts.fragment))


def _decode(raw: bytes, content_type: str = "") -> str:
    """站点是 GB2312/GBK 编码，做容错解码。"""
    tries = []
    m = re.search(r"charset=([\w-]+)", content_type, re.I)
    if m:
        tries.append(m.group(1))
    head = raw[:2048].decode("ascii", "ignore")
    m = re.search(r'charset=["\']?([\w-]+)', head, re.I)
    if m:
        tries.append(m.group(1))
    tries += ["utf-8", "gb18030"]

    seen = set()
    for enc in tries:
        enc = enc.lower().replace("gb2312", "gb18030").replace("gbk", "gb18030")
        if enc in seen:
            continue
        seen.add(enc)
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def fetch(url: str) -> str:
    """带重试 + 换域名的 GET，返回解码后的 HTML。"""
    errors: list[str] = []
    host = urlsplit(url).hostname or ""
    hosts = HOST_CANDIDATES if host in HOST_CANDIDATES else [host]

    for attempt in range(1, RETRIES + 1):
        for h in hosts:
            target = _swap_host(url, h)
            req = urllib.request.Request(
                target,
                headers={
                    "User-Agent": UA,
                    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                    "Accept-Encoding": "identity",
                    "Referer": BASE_URL,
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                    raw = resp.read()
                    _log(f"[ok] {target}  {len(raw)} bytes")
                    return _decode(raw, resp.headers.get("Content-Type", ""))
            except (urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
                errors.append(f"{target} -> {exc}")
                _log(f"[warn] 第 {attempt} 次失败: {target} ({exc})")
        if attempt < RETRIES:
            time.sleep(2 * attempt)

    raise RuntimeError("抓取失败:\n  " + "\n  ".join(errors))


# --------------------------------------------------------------------------- #
# 解析
# --------------------------------------------------------------------------- #
def _anchor_href(attrs: str) -> str:
    m = HREF_RE.search(attrs)
    if not m:
        return ""
    return next(g for g in m.groups() if g is not None).strip()


def _strip_tags(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def parse_list_page(page: str, base: str = BASE_URL) -> tuple[str, str, dt.date]:
    """从列表页找出最新一期文章的链接，返回 (标题, 链接, 日期)。"""
    best: tuple[dt.date, str, str] | None = None

    for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", page, re.I | re.S):
        attrs, inner = m.group(1), m.group(2)
        href = _anchor_href(attrs)
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue

        candidates = [_strip_tags(inner)]
        t = TITLE_ATTR_RE.search(attrs)
        if t:
            candidates.append(html.unescape(next(g for g in t.groups() if g is not None)))

        date, title = None, ""
        for cand in candidates:
            hit = TITLE_RE.search(cand)
            if hit:
                y, mo, d = (int(x) for x in hit.groups())
                try:
                    date, title = dt.date(y, mo, d), cand
                    break
                except ValueError:
                    continue
        if date is None:
            continue

        url = urljoin(base, href)
        if best is None or date > best[0]:
            best = (date, url, title)

    if best is None:
        raise RuntimeError("列表页里没有找到“免费v2ray账号分享”文章，页面结构可能变了")
    return best[2], best[1], best[0]


def parse_article_page(page: str, base: str) -> str:
    """从文章页找出节点文件（32 位 hex 的 .htm）链接。"""
    hits: list[str] = []
    for m in re.finditer(r"<a\b([^>]*)>(.*?)</a>", page, re.I | re.S):
        href = _anchor_href(m.group(1))
        if not href:
            continue
        name = href.rsplit("/", 1)[-1].split("?")[0]
        if NODE_FILE_RE.fullmatch(name) or NODE_FILE_RE.fullmatch(_strip_tags(m.group(2))):
            hits.append(urljoin(base, href))
    if not hits:
        # 兜底：全文里直接搜文件名
        hits = [urljoin(base, m.group(0)) for m in NODE_FILE_RE.finditer(page)]
    if not hits:
        raise RuntimeError("文章页里没有找到形如 xxxx.htm 的节点文件链接")
    return hits[0]


def html_to_text(page: str) -> str:
    """粗略 HTML 转文本，保留换行，够用即可。"""
    s = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", "", page)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</(p|div|tr|li|h[1-6]|table|center|fieldset)>", "\n", s)
    s = re.sub(r"(?i)<(p|div|tr|li|h[1-6]|table|center)\b[^>]*>", "\n", s)
    s = re.sub(r"(?s)<!--.*?-->", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[ \t\u00a0]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def extract_nodes(page: str) -> list[str]:
    """抽出 ss:// vmess:// vless:// ... 节点，一行一个并去重。"""
    nodes, seen = [], set()
    for line in html_to_text(page).split("\n"):
        for m in NODE_RE.finditer(line):
            node = m.group(0).rstrip(",;、。")
            if node and node not in seen:
                seen.add(node)
                nodes.append(node)
    return nodes


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def build(out_path: str, raw: bool = False) -> int:
    list_html = fetch(BASE_URL)
    title, article_url, _date = parse_list_page(list_html)
    _log(f"[info] 最新一期: {title} -> {article_url}")

    article_html = fetch(article_url)
    node_url = parse_article_page(article_html, article_url)
    _log(f"[info] 节点文件: {node_url}")

    node_html = fetch(node_url)
    nodes = extract_nodes(node_html)
    if not nodes:
        _log("[warn] 没解析到节点，可能页面结构变化，仍写出正文")

    now_cst = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    lines = [
        "# freefq.com 免费 v2ray 节点",
        f"# 文章: {title}",
        f"# 文章链接: {article_url}",
        f"# 节点文件: {node_url}",
        f"# 抓取时间: {now_cst:%Y-%m-%d %H:%M:%S} (UTC+8)",
        f"# 节点数量: {len(nodes)}",
        "",
    ]
    lines += [html_to_text(node_html), ""] if raw else nodes

    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines).rstrip() + "\n")

    _log(f"[done] 已写入 {os.path.abspath(out_path)}，节点 {len(nodes)} 个")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="抓取 freefq.com 最新免费 v2ray 节点并保存为 txt")
    ap.add_argument("-o", "--output", default="freefq-v2ray.txt", help="输出文件名")
    ap.add_argument("--raw", action="store_true", help="保留整页清理后的正文，而不是只列节点")
    args = ap.parse_args()

    try:
        return build(args.output, args.raw)
    except Exception as exc:  # noqa: BLE001
        _log(f"[error] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())