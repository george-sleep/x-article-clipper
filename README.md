# x-article-clipper

把 X（Twitter）长文章（Article）完整剪藏进 Obsidian：全文、图片、代码块、图注、视频预览，按原文位置排版。纯 Python 标准库，零依赖，免登录，无需 API key。

## 原理

x.com 本站有登录墙，但 FxEmbed（FxTwitter）的公开镜像接口没有。请求 `https://api.fxtwitter.com/<user>/status/<id>` 返回的帖子 JSON 里带一个 `article` 字段，包含长文标题和全文分块（`article.content.blocks`）。正文里的媒体实体只带 `mediaId` 引用，图片 URL 在 `media_entities` 数组里，按 ID 映射即可还原图文位置。

注意：裸的 Article 链接（`x.com/i/article/<id>`）没有接口，必须用承载它的帖子链接。

## 用法

```bash
# 打印长文全文
python3 read-article.py https://x.com/<user>/status/<id>

# 剪藏为 Markdown（默认输出到 ~/obsidian-clips，图片在 assets/）
python3 article-to-obsidian.py https://x.com/<user>/status/<id>

# 指定输出目录（例如 Obsidian vault 里的文章目录）
X_ARTICLE_CLIP_DIR="/path/to/vault/raw/articles" \
  python3 article-to-obsidian.py https://x.com/<user>/status/<id> --tags=剪藏
```

剪藏结果：带 frontmatter（标题/作者/原文链接/发布日期/标签）的 Markdown，图片下载到 `assets/` 用相对路径嵌入，视频以预览图 + 图注 + 原视频链接形式保留。`--force` 覆盖同名笔记。

## 致谢

`article` 字段的发现来自 x-post-reader 项目的介绍文章；FxEmbed 接口由 FxTwitter 提供。请合理使用，尊重原作者版权，剪藏仅供个人存档。

## License

MIT
