#!/usr/bin/env python3
"""
读 news.json + html/模板/template.html，生成静态新闻页 news.html。
保留模板的 <style> 与 <script>，用 news.json 数据填充 sidebar 分类目录与 main 文章流。
日后 news.json 更新后重跑本脚本即可刷新页面。
"""
import html
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).parent
TEMPLATE = ROOT / "html" / "模板" / "template.html"
JSON_DIR = ROOT / "json"   # fetch_news.py 按小时归档的 json 都在这里
HTML_DIR = ROOT / "html"   # 生成的 html 用同一时间戳同名配对归档到这里


def extract_block(text, tag):
    """提取 <tag ...>...</tag> 之间的内层文本（非贪婪，跨行）。"""
    m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", text, re.DOTALL)
    return m.group(1).strip() if m else ""


# 北京时间（UTC+8）：统一展示时区，海外源 RSS 的 UTC 时间不再偏早 8 小时
BJT = timezone(timedelta(hours=8))


def fmt_time(pub, ref_year=None):
    """从 RFC822 published 取北京时间"月-日 HH:MM"；与 ref_year 不同年则前缀年份(年-月-日 HH:MM)。
    无时区信息则回退到字符串里的 HH:MM。"""
    if not pub:
        return ""
    try:
        dt = parsedate_to_datetime(pub)
        if dt.tzinfo is not None:
            dt = dt.astimezone(BJT)
        if ref_year is not None and dt.year != ref_year:
            return dt.strftime("%Y-%m-%d %H:%M")
        return dt.strftime("%m-%d %H:%M")
    except Exception:
        m = re.search(r"\d{1,2}:\d{2}", pub)
        return m.group(0) if m else ""


# 排序用的"发布时刻"：解析失败 / 无时间的条目排到最后
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _pub_sort_key(pub):
    """把 RFC822 published 转成可比较的 aware datetime，供按时间倒序排列。"""
    try:
        dt = parsedate_to_datetime(pub)
        if dt is not None:
            return dt
    except Exception:
        pass
    return _EPOCH


def latest_json_path():
    """json/ 下按文件名（北京时间戳 YYYYMMDD_HH）取最新的归档。
    文件名定宽数字 → 字典序即时间序，reverse 取首即为最新。"""
    files = sorted(JSON_DIR.glob("news_*.json"), reverse=True)
    if not files:
        sys.exit("❌ json/ 下没有 news_*.json 归档，请先运行 fetch_news.py")
    return files[0]


def main():
    # 读 json/ 下最新一期归档，html 用同一时间戳同名配对输出到 html/
    news_json = latest_json_path()
    stamp = news_json.stem  # 如 news_20260626_15
    out_path = HTML_DIR / f"{stamp}.html"
    HTML_DIR.mkdir(exist_ok=True)

    tpl = TEMPLATE.read_text(encoding="utf-8")
    style = extract_block(tpl, "style")
    script = extract_block(tpl, "script")

    data = json.loads(news_json.read_text(encoding="utf-8"))
    sources = data.get("sources", {})
    total = sum(s.get("count", 0) for s in sources.values())

    # 顶部更新时间（news.json 的 updated 为 UTC，转为北京时间展示）
    updated_raw = data.get("updated", "")
    current_year = None
    try:
        upd = datetime.fromisoformat(updated_raw.replace("Z", "+00:00"))
        if upd.tzinfo is None:
            upd = upd.replace(tzinfo=timezone.utc)  # 兜底：无时区时按 UTC 解读
        upd_bjt = upd.astimezone(BJT)
        updated_str = upd_bjt.strftime("%H:%M, %b %d 北京时间")
        current_year = upd_bjt.year  # 跨年判定基准：本期更新时间的年份
    except Exception:
        updated_str = updated_raw[:16]

    # 左侧 category-list：每个源一项（中文名 + 篇数）；带 data-source 供点击筛选
    cat_items = []
    for key, s in sources.items():
        name = html.escape(str(s.get("name_cn", key)))
        name_en_upper = html.escape(str(s.get("name", key))).upper()
        count = f"{s.get('count', 0):02d}"
        cat_items.append(
            '                    <div class="category-item"'
            f' data-source="{html.escape(key)}"'
            f' data-name-cn="{name}"'
            f' data-name-en="{name_en_upper}"'
            ' role="button" tabindex="0">\n'
            f'                        <span class="category-name serif-italic">{name}</span>\n'
            f'                        <span class="category-count sans-regular">{count}</span>\n'
            '                    </div>'
        )
    category_html = "\n".join(cat_items)

    # 右侧 feed-list：所有源扁平化后按发布时间倒序（最新在上）；无 / 解析失败的时间排最后
    flat = []
    for key, s in sources.items():
        name_cn = html.escape(str(s.get("name_cn", key)))
        name_en = html.escape(str(s.get("name", key))).upper()
        for a in s.get("articles", []):
            flat.append((_pub_sort_key(a.get("published", "")), key, name_cn, name_en, a))
    flat.sort(key=lambda x: x[0], reverse=True)

    rows = []
    for _, key, name_cn, name_en, a in flat:
        title_cn = a.get("title_cn") or a.get("title", "")
        title_en = a.get("title", "")
        url = a.get("url", "#")
        time_s = fmt_time(a.get("published", ""), current_year)
        rows.append(
            f'                <a href="{html.escape(url, quote=True)}"'
            f' title="{html.escape(title_en)}"'
            f' class="article-row" data-source="{html.escape(key)}"'
            ' target="_blank" rel="noopener">\n'
            f'                    <div class="source-label sans-regular">{name_cn}</div>\n'
            '                    <div class="article-body">\n'
            f'                        <span class="title serif-italic">{html.escape(title_cn)}</span>\n'
            '                        <div class="meta">\n'
            f'                            <span class="time sans-regular">{html.escape(time_s)}</span>\n'
            f'                            <span class="tag sans-bold-condensed">{name_en}</span>\n'
            '                        </div>\n'
            '                    </div>\n'
            '                    <div class="arrow-indicator">→</div>\n'
            '                </a>'
        )
    feed_html = "\n".join(rows)

    page = f"""<html lang="zh">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>每日财经新闻 · Daily Financial News</title>
    <style>
{style}

        /* —— 适配大量条目（240+）的覆盖：原模板 2.8rem 大标题只适合少量条目 —— */
        .feed-list .article-row {{ padding: 0.9rem 0; grid-template-columns: 100px 1fr 30px; }}
        .feed-list .article-body .title {{ font-size: 1.15rem; line-height: 1.35; }}
        .feed-list .source-label {{ padding-top: 0.2rem; font-size: 0.7rem; }}
        .feed-list .arrow-indicator {{ padding-top: 0.2rem; font-size: 1rem; }}
    </style>
</head>
<body>

    <div class="halftone-overlay"></div>

    <div class="layout-container">

        <aside class="sidebar">
            <div class="top-section">
                <div class="brand-pill" id="brand-pill" role="button" tabindex="0" title="回到全部">
                    <div class="brand-dot"></div>
                    <span class="sans-regular">每日财经 / Daily Index</span>
                </div>

                <nav class="category-list">
{category_html}
                </nav>
            </div>

            <div class="bottom-section">
                <p class="sans-regular" id="feed-meta" style="opacity: 0.5;" data-total="{total}" data-updated="{html.escape(updated_str)}">共 {total} 篇 · {html.escape(updated_str)}</p>
            </div>
        </aside>


        <main class="main-content">
            <header class="content-header">
                <span class="sans-regular" id="feed-title" data-default="Recent Feed · 最新动态">Recent Feed · 最新动态</span>
                <span class="sans-regular">Updated: {html.escape(updated_str)}</span>
            </header>

            <div class="feed-list">
{feed_html}
                <div id="feed-empty" style="display:none; padding:2rem 0; opacity:0.5;">暂无文章</div>
            </div>

            <footer class="footer-social">
                <p class="sans-regular" style="opacity: 0.6; margin-bottom: 0.5rem;">Generated by</p>
                <p class="serif-italic" style="font-size: 1.2rem;">news-daily · DeepSeek v4-flash</p>
            </footer>
        </main>
    </div>

    <script>
{script}
    </script>
</body></html>
"""

    out_path.write_text(page, encoding="utf-8")

    # Pages 固定入口：把最新一期页面额外写到 dist/index.html（GitHub Pages 根，固定文件名）
    dist_dir = ROOT / "dist"
    dist_dir.mkdir(exist_ok=True)
    (dist_dir / "index.html").write_text(page, encoding="utf-8")

    print(f"✅ 已生成 {out_path}")
    print(f"📄 Pages 入口: {dist_dir / 'index.html'}")
    print(f"   {total} 篇文章 · {len(sources)} 个源 · 更新于 {updated_str}")


if __name__ == "__main__":
    main()
