#!/usr/bin/env python3
"""Read an X Article's full text via the FxEmbed status JSON.

Borrowed method (2026-12-12, via @CryY666666's article on x-post-reader):
FxEmbed's status JSON carries an `article` field with title + content
blocks; xkit's `read` does not surface it. Stdlib only, no login, no key.

Usage: read-article.py <x.com post url | user/status_id>
Prints title and body text. Exits non-zero if the post has no article.
"""
import json
import re
import sys
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (compatible; muse-xkit-article/1.0)"}


def parse(arg):
    m = re.search(r"x\.com/([^/]+)/status/(\d+)", arg)
    if m:
        return m.group(1), m.group(2)
    m = re.match(r"([^/]+)/(\d+)$", arg)
    if m:
        return m.group(1), m.group(2)
    raise SystemExit(f"无法解析帖子链接: {arg}（需要 x.com/<user>/status/<id>）")

def fetch_bytes(url, timeout=30, tries=5):
    """GET with retry: large FxEmbed responses sometimes truncate
    mid-body (http.client.IncompleteRead) on some network paths
    (e.g. behind certain proxies, where urllib reads get cut but
    requests/curl pass). Uses requests when available, else urllib."""
    last = None
    for attempt in range(tries):
        try:
            try:
                import requests
            except ImportError:
                requests = None
            if requests is not None:
                resp = requests.get(url, headers=UA, timeout=timeout)
                resp.raise_for_status()
                return resp.content
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # IncompleteRead, URLError, timeout...
            last = exc
            if attempt < tries - 1:
                time.sleep(2 * (attempt + 1))
    raise last


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    user, sid = parse(sys.argv[1])
    url = f"https://api.fxtwitter.com/{user}/status/{sid}"
    data = json.loads(fetch_bytes(url))
    tweet = data.get("tweet") or {}
    article = tweet.get("article")
    if not article:
        raise SystemExit("该帖子不含 Article（普通帖子请用 ./xkit read）")
    print(f"# {article.get('title', '')}")
    print(f"作者 @{user} · Article {article.get('id', '')} · {article.get('created_at', '')}")
    print()
    for block in (article.get("content") or {}).get("blocks", []):
        text = (block.get("text") or "").strip()
        if not text:
            continue
        btype = block.get("type", "")
        if btype.startswith("header"):
            print(f"\n## {text}\n")
        elif btype == "unordered-list-item":
            print(f"- {text}")
        elif btype == "ordered-list-item":
            print(f"1. {text}")
        else:
            print(text)
            print()


if __name__ == "__main__":
    main()
