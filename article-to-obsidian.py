#!/usr/bin/env python3
"""Clip an X Article into an Obsidian notebook as Markdown.

Fetches the FxEmbed status JSON, extracts article title/body/links/images,
downloads images locally, and writes a note with frontmatter into
$X_ARTICLE_CLIP_DIR (default ~/obsidian-clips; images in its assets/).
Stdlib only, no login, no key.

Usage: article-to-obsidian.py <x.com post url | user/status_id> [--tags a,b] [--force]
"""
import json
import os
import re
import sys
import time
import urllib.request
from datetime import date

UA = {"User-Agent": "Mozilla/5.0 (compatible; x-article-clipper/1.0)"}
# Output directory; override with X_ARTICLE_CLIP_DIR, e.g. your Obsidian
# vault's articles folder. Images go into its assets/ subfolder.
ARTICLES = os.path.expanduser(
    os.environ.get("X_ARTICLE_CLIP_DIR", "~/obsidian-clips"))
ASSETS = os.path.join(ARTICLES, "assets")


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


def fetch_json(url):
    return json.loads(fetch_bytes(url))


def download(url, dest):
    data = fetch_bytes(url, timeout=60)
    with open(dest, "wb") as f:
        f.write(data)
    return len(data)


def img_ext(url):
    m = re.search(r"\.(jpg|jpeg|png|gif|webp)(\?|$)", url, re.I)
    if m:
        return "." + m.group(1).lower().replace("jpeg", "jpg")
    if "format=png" in url:
        return ".png"
    return ".jpg"


def apply_links(text, block):
    """Wrap data.urls ranges as markdown links (apply back to front)."""
    urls = (block.get("data") or {}).get("urls") or []
    for u in sorted(urls, key=lambda x: x.get("fromIndex", 0), reverse=True):
        a, b = u.get("fromIndex"), u.get("toIndex")
        href = u.get("text") or ""
        if a is None or b is None or not href.startswith("http"):
            continue
        label = text[a:b]
        if label == href:
            continue  # bare URL already readable/clickable in Obsidian
        text = text[:a] + f"[{label}]({href})" + text[b:]
    return text


def apply_styles(text, block):
    for s in sorted(block.get("inlineStyleRanges") or [],
                    key=lambda x: x.get("offset", 0), reverse=True):
        a = s.get("offset", 0)
        b = a + s.get("length", 0)
        if b > len(text) or a >= b:
            continue
        seg = text[a:b]
        if s.get("style") == "Bold":
            text = text[:a] + f"**{seg}**" + text[b:]
        elif s.get("style") == "Italic":
            text = text[:a] + f"*{seg}*" + text[b:]
    return text


def media_url_from_entity(entity):
    data = entity.get("data") or {}
    for path in (("media_info", "original_img_url"),
                 ("media", "media_info", "original_img_url"),
                 ("original_img_url",), ("url",), ("src",)):
        cur = data
        for k in path:
            if isinstance(cur, dict) and k in cur:
                cur = cur[k]
            else:
                cur = None
                break
        if isinstance(cur, str) and cur.startswith("http"):
            return cur
    return None


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    tags = ["x-article", "剪藏"]
    for a in sys.argv[1:]:
        if a.startswith("--tags="):
            tags += [t.strip() for t in a[7:].split(",") if t.strip()]
    if len(args) != 1:
        raise SystemExit(__doc__)
    user, sid = parse(args[0])
    data = fetch_json(f"https://api.fxtwitter.com/{user}/status/{sid}")
    tweet = data.get("tweet") or {}
    article = tweet.get("article")
    if not article:
        raise SystemExit("该帖子不含 Article（普通帖子请用 ./xkit read）")

    os.makedirs(ASSETS, exist_ok=True)
    title = article.get("title") or "未命名"
    aid = article.get("id", sid)
    published = (article.get("created_at") or "")[:10]
    author_name = (tweet.get("author") or {}).get("name", user)

    img_counter = [0]
    downloaded = {}

    def embed_image(url):
        if url in downloaded:
            return downloaded[url]
        img_counter[0] += 1
        fname = f"{aid}-{img_counter[0]:02d}{img_ext(url)}"
        dest = os.path.join(ASSETS, fname)
        try:
            download(url, dest)
            rel = f"assets/{fname}"
        except Exception as e:
            rel = url  # fall back to remote URL, note still usable
            print(f"[warn] 图片下载失败，保留远程链接: {url} ({e})", file=sys.stderr)
        downloaded[url] = rel
        return rel

    content = article.get("content") or {}
    raw_map = content.get("entityMap") or {}
    if isinstance(raw_map, list):
        entity_map = {str(e.get("key")): (e.get("value") or {})
                      for e in raw_map if isinstance(e, dict)}
    else:
        entity_map = raw_map
    # MEDIA entities only carry mediaId refs; URLs live in media_entities.
    media_by_id = {str(me.get("media_id")): me
                   for me in article.get("media_entities") or []}
    placed_media = set()
    lines = []

    def embed_media_entity(me):
        """Embed one media_entity; returns markdown lines or []."""
        info = me.get("media_info") or {}
        placed_media.add(str(me.get("media_id")))
        if info.get("__typename") == "ApiVideo":
            preview = (info.get("preview_image") or {}).get("original_img_url")
            mp4s = [v for v in info.get("variants") or []
                    if v.get("content_type") == "video/mp4" and v.get("url")]
            out = []
            if preview:
                out += [f"![]({embed_image(preview)})", ""]
            if mp4s:
                best = max(mp4s, key=lambda v: v.get("bit_rate") or 0)
                out += [f"[▶ 观看原视频]({best['url']})", ""]
            return out
        url = info.get("original_img_url")
        if url:
            return [f"![]({embed_image(url)})", ""]
        return []

    cover = ((article.get("cover_media") or {}).get("media_info") or {}).get("original_img_url")
    if cover:
        lines.append(f"![]({embed_image(cover)})")
        lines.append("")

    for block in content.get("blocks", []):
        btype = block.get("type", "")
        text = (block.get("text") or "").strip()
        if btype == "atomic":
            placed = False
            for er in block.get("entityRanges") or []:
                ent = entity_map.get(str(er.get("key"))) or {}
                etype = ent.get("type")
                edata = ent.get("data") or {}
                if etype == "DIVIDER":
                    lines += ["---", ""]
                    placed = True
                elif etype == "MARKDOWN" and edata.get("markdown"):
                    lines += [edata["markdown"].rstrip(), ""]
                    placed = True
                elif etype == "MEDIA":
                    for item in edata.get("mediaItems") or []:
                        me = media_by_id.get(str(item.get("mediaId")))
                        if me:
                            got = embed_media_entity(me)
                            if got:
                                lines += got
                                placed = True
                    caption = (edata.get("caption") or "").strip()
                    if caption and placed:
                        lines += [f"*{caption}*", ""]
                else:
                    url = media_url_from_entity(ent)
                    if url:
                        lines.append(f"![]({embed_image(url)})")
                        lines.append("")
                        placed = True
            if not placed and text:
                lines.append(text)
                lines.append("")
            continue
        if not text:
            continue
        text = apply_styles(apply_links(text, block), block)
        if btype == "header-one":
            lines += [f"# {text}", ""]
        elif btype == "header-two":
            lines += [f"## {text}", ""]
        elif btype == "header-three":
            lines += [f"### {text}", ""]
        elif btype == "unordered-list-item":
            lines.append(f"- {text}")
        elif btype == "ordered-list-item":
            lines.append(f"1. {text}")
        elif btype == "blockquote":
            lines += [f"> {text}", ""]
        else:
            lines += [text, ""]

    # Any media not placed inline: append so nothing is lost.
    leftover = [me for mid, me in media_by_id.items()
                if mid not in placed_media]
    if leftover:
        lines += ["## 附图", ""]
        for me in leftover:
            lines += embed_media_entity(me)

    safe_title = re.sub(r'[\\/:*?"<>|]', "", title).strip()[:60]
    base = f"{published or date.today().isoformat()}-{safe_title}"
    path = os.path.join(ARTICLES, base + ".md")
    if "--force" not in sys.argv:
        n = 2
        while os.path.exists(path):
            path = os.path.join(ARTICLES, f"{base}-{n}.md")
            n += 1

    front = [
        "---",
        f'title: "{title}"',
        f'author: "{author_name} (@{user})"',
        f'source: "https://x.com/{user}/status/{sid}"',
        f'article: "https://x.com/i/article/{aid}"',
        f"published: {published}",
        f"clipped: {date.today().isoformat()}",
        "tags: [" + ", ".join(tags) + "]",
        "---",
        "",
        f"# {title}",
        "",
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(front + lines).rstrip() + "\n")
    print(path)
    print(f"图片 {img_counter[0]} 张 -> {ASSETS}")


if __name__ == "__main__":
    main()
