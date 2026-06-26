#!/usr/bin/env python3
"""
每日抓取路透社、彭博社、华尔街日报头条
通过 Google News RSS 聚合（本地运行需开代理）
财新走第三方全文 RSS 镜像（含全文）；海外源英文标题用 DeepSeek 翻译为中文。
"""
import feedparser
import json
import hashlib
import os
import socket
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Windows 控制台默认 GBK，打印 emoji/中文会 UnicodeEncodeError 崩溃；强制 stdout/stderr 用 UTF-8
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ========== 新闻源配置 ==========
SOURCES = {
    # 【暂停】财新：VPN 全局模式下国内站 quanwenrss.com 走海外出口，抓取不稳定。
    # 恢复直连（关闭 VPN）后取消下面注释即可重新启用；CONTEXT.md「全文源」概念保留。
    # "caixin": {
    #     "name": "Caixin",
    #     "name_cn": "财新网",
    #     # 直接 RSS（全文，第三方全文镜像），其余源均为 Google News 聚合的英文头条
    #     "rss": "https://quanwenrss.com/caixin",
    #     "is_chinese": True,  # 中文源：跳过翻译
    #     # 全文镜像失效时的兜底：降级到 Google News 聚合（仅标题）
    #     "fallback_rss": "https://news.google.com/rss/search?q=(aluminium+OR+aluminum)+site:caixin.com&hl=en-US&gl=US&ceid=US:en",
    # },
    "bloomberg": {
        "name": "Bloomberg",
        "name_cn": "彭博社",
        "rss": "https://news.google.com/rss/search?q=site:bloomberg.com&hl=en-US&gl=US&ceid=US:en&when=12h",
    },
    "reuters": {
        "name": "Reuters",
        "name_cn": "路透社",
        "rss": "https://news.google.com/rss/search?q=site:reuters.com&hl=en-US&gl=US&ceid=US:en&when=12h",
    },
    "wsj": {
        "name": "Wall Street Journal",
        "name_cn": "华尔街日报",
        "rss": "https://news.google.com/rss/search?q=site:wsj.com&hl=en-US&gl=US&ceid=US:en&when=12h",
    },
    "ft": {
        "name": "Financial Times",
        "name_cn": "金融时报",
        "rss": "https://news.google.com/rss/search?q=site:ft.com&hl=en-US&gl=US&ceid=US:en&when=12h",
    },
    "cnbc": {
        "name": "CNBC",
        "name_cn": "CNBC",
        "rss": "https://news.google.com/rss/search?q=site:cnbc.com&hl=en-US&gl=US&ceid=US:en&when=12h",
    },
    "scmp": {
        "name": "South China Morning Post",
        "name_cn": "南华早报",
        "rss": "https://news.google.com/rss/search?q=site:scmp.com&hl=en-US&gl=US&ceid=US:en&when=12h",
    },
    "marketwatch": {
        "name": "MarketWatch",
        "name_cn": "MarketWatch",
        "rss": "https://news.google.com/rss/search?q=site:marketwatch.com&hl=en-US&gl=US&ceid=US:en&when=12h",
    },
    "yahoofinance": {
        "name": "Yahoo Finance",
        "name_cn": "雅虎财经",
        "rss": "https://news.google.com/rss/search?q=site:finance.yahoo.com&hl=en-US&gl=US&ceid=US:en&when=12h",
    },
}

OUTPUT_DIR = Path(__file__).parent
BJT = timezone(timedelta(hours=8))  # 北京时间：归档文件名与 updated 字段统一用此时区
MAX_ARTICLES = 50  # 每个源最多取多少条

# ========== DeepSeek 翻译配置 ==========
# OpenAI 兼容接口。国内可直连 api.deepseek.com，无需代理。
# _deepseek_post 用独立的 ProxyHandler({}) opener，与下面全局代理 opener 隔离，确保不被 HTTPS_PROXY 带偏。
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODEL = "deepseek-v4-flash"
TRANSLATE_BATCH = 40  # 每批最多翻译多少条标题（9 源 × 15 条 ≈ 120 条 → 3 批内）
# 从环境变量读取；未设置则跳过翻译，不报错（本地 set DEEPSEEK_API_KEY=...，Actions 用 secret 注入）
_DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")

# feedparser/urllib 的网络超时：单个源最多等 20s，避免某个源卡死整个抓取
socket.setdefaulttimeout(20)

# 本地运行走代理：海外源（Google News）需要海外网络。设置环境变量 HTTPS_PROXY / HTTP_PROXY / ALL_PROXY 即可。
# 例（Windows，Clash/V2Ray 本地 HTTP 代理端口，按实际改）:  set HTTPS_PROXY=http://127.0.0.1:7890
# 仅支持 HTTP 代理；SOCKS 代理需先 pip install pysocks 并用 socks5h:// 前缀。
# 注意：此全局代理只用于抓取源；DeepSeek 调用见 _deepseek_post，显式禁用代理走国内直连。
_PROXY = (
        os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
        or os.environ.get("ALL_PROXY")
)
if _PROXY:
    urllib.request.install_opener(
        urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": _PROXY, "https": _PROXY})
        )
    )
    print(f"🌐 通过代理抓取: {_PROXY}")


def _clean_title(title):
    """去掉 Google News 加的 " - 媒体名" 后缀，得到干净标题。"""
    return title.split(" - ")[0].strip()


# ========== 抓取层 ==========

def _parse_feed(url):
    """单次抓取并解析一个 RSS URL。返回 (entries, error_or_None)。"""
    feed = feedparser.parse(url)
    # feedparser 会把网络/解析错误吞成 bozo 空 feed（不抛异常），这里还原真实原因
    if feed.bozo and not feed.entries:
        return [], f"源无响应或解析失败: {feed.bozo_exception}"
    return list(feed.entries), None


def _entries_to_articles(entries):
    """feedparser entries → 标准化 article 列表。"""
    articles = []
    for entry in entries[:MAX_ARTICLES]:
        # 全文 RSS（如财新）可能把正文放在 content 而非 summary
        summary = entry.get("summary", "")
        if not summary and entry.get("content"):
            summary = entry["content"][0].get("value", "")
        articles.append({
            "title": entry.get("title", ""),
            "url": entry.get("link", ""),
            "published": entry.get("published", ""),
            "summary": summary,
        })
    return articles


def fetch_source(key, config):
    """抓取单个新闻源：主 URL 重试 3 次 → 仍空则中文全文源降级聚合兜底。"""
    print(f"  正在抓取 {config['name_cn']} ({config['name']})...")
    primary = config["rss"]
    fallback = config.get("fallback_rss")  # 仅财新有
    is_chinese = config.get("is_chinese", False)

    last_err = None
    for attempt in range(3):  # 初试 + 重试 2 次，退避 2s / 4s
        entries, err = _parse_feed(primary)
        if entries:
            arts = _entries_to_articles(entries)
            print(f"  ✅ {config['name_cn']}: 获取到 {len(arts)} 篇")
            return arts
        last_err = err or "返回 0 条"
        if attempt < 2:
            print(f"  ⚠️ {config['name_cn']}: 第 {attempt + 1} 次抓取失败（{last_err}），重试...")
            time.sleep(2 * (attempt + 1))

    # 主 URL 三次全失败：中文全文源降级到 Google News 聚合（仅标题）
    if is_chinese and fallback:
        print(f"  🔄 {config['name_cn']}: 全文镜像失效，降级到 Google News 聚合（仅标题）...")
        entries, err = _parse_feed(fallback)
        if entries:
            arts = _entries_to_articles(entries)
            for a in arts:
                a["degraded"] = True  # 标记，供 md 显示降级提示
            print(f"  ✅ {config['name_cn']}: 降级获取到 {len(arts)} 篇（仅标题）")
            return arts
        print(f"  ❌ {config['name_cn']}: 降级也失败（{err}）")
    else:
        print(f"  ❌ {config['name_cn']}: 抓取失败 - {last_err}")
    return []


# ========== 翻译层（DeepSeek）==========

def _deepseek_post(payload, timeout=60):
    """发一次 DeepSeek 请求，强制不走代理（国内直连）。
    用独立的 ProxyHandler({}) opener（空映射 = 显式禁用所有代理），与全局 install_opener 完全隔离。"""
    req = urllib.request.Request(
        DEEPSEEK_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {_DEEPSEEK_API_KEY}",
        },
        method="POST",
    )
    no_proxy_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with no_proxy_opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"DeepSeek HTTP {e.code}: {body}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"DeepSeek 网络错误: {e.reason}") from None


def _translate_batch(titles):
    """翻译一批标题，返回 {英文: 中文}。失败抛异常由上层重试。"""
    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": [
            {
                "role": "system",
                "content": "You are a financial news translator. Return ONLY a json object "
                           "mapping each English title to its concise Chinese translation. "
                           "Localize financial shorthand (Fed→美联储, ECB→欧洲央行, BOJ→日本央行); "
                           "translate company/person names by Chinese financial convention "
                           "(Apple→苹果, Powell→鲍威尔); preserve tickers and numbers. "
                           'Schema: {"<english title>": "<中文标题>"}. '
                           "Keys must be byte-identical to the inputs.",
            },
            {
                "role": "user",
                "content": "Translate these English financial news titles to Chinese. "
                           "Return a json object mapping each original English title "
                           "to its Chinese translation.\n\n"
                           + json.dumps(titles, ensure_ascii=False),
            },
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
        "max_tokens": 99999,
        "stream": False,
    }
    data = _deepseek_post(payload)
    content = data["choices"][0]["message"]["content"]
    mapping = json.loads(content)  # 截断/格式错误会抛异常 → 上层重试
    if not isinstance(mapping, dict):
        raise ValueError(f"返回非 json object: {type(mapping)}")
    return mapping


def translate_titles(titles):
    """批量翻译英文标题 → {英文标题: 中文标题}。
    分批 + 每批重试 3 次；单批彻底失败则该批原样回退（值=键），不阻断。"""
    if not titles:
        return {}
    titles = list(dict.fromkeys(titles))  # 去重保序，省 token
    result = {}
    for i in range(0, len(titles), TRANSLATE_BATCH):
        batch = titles[i:i + TRANSLATE_BATCH]
        batch_no = i // TRANSLATE_BATCH + 1
        last_err = None
        for attempt in range(3):
            try:
                mapping = _translate_batch(batch)
                for t in batch:  # 模型漏译的标题原样回退
                    if t not in mapping or not mapping[t]:
                        mapping[t] = t
                result.update(mapping)
                last_err = None
                break
            except Exception as e:
                last_err = e
                if attempt < 2:
                    print(f"  ⚠️ 翻译第 {batch_no} 批失败（{e}），重试...")
                    time.sleep(2 * (attempt + 1))
        if last_err:
            print(f"  ❌ 翻译第 {batch_no} 批彻底失败（{last_err}），该批回退英文")
            for t in batch:
                result[t] = t
    return result


# ========== 渲染层 ==========

def generate_markdown(all_data):
    """生成可读的 Markdown 摘要（海外源显示中文标题）。"""
    now = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M 北京时间")
    lines = [
        f"# 📰 每日财经新闻摘要",
        f"**更新时间：{now}**",
        "",
        "> 来源：" + " · ".join(cfg["name_cn"] for cfg in SOURCES.values()),
        "",
        "---",
        "",
    ]

    emoji_map = {"caixin": "🟥", "reuters": "🔴", "bloomberg": "🟢", "wsj": "🔵", "ft": "🟡", "cnbc": "🟠", "scmp": "🟣",
                 "marketwatch": "🟤", "yahoofinance": "⚪"}

    for key, articles in all_data.items():
        cfg = SOURCES[key]
        emoji = emoji_map.get(key, "📌")
        is_chinese = cfg.get("is_chinese", False)
        lines.append(f"## {emoji} {cfg['name_cn']} ({cfg['name']})")
        lines.append("")
        if not articles:
            lines.append("> ⚠️ 本次未获取到文章")
            lines.append("")
            continue
        # 全文镜像失效、降级聚合时提示
        if any(a.get("degraded") for a in articles):
            lines.append("> ⚠️ 全文镜像失效，本次为 Google News 聚合兜底（仅标题）")
            lines.append("")
        for i, a in enumerate(articles, 1):
            if is_chinese:
                display = a["title"].strip()
            else:
                # 海外源优先中文标题；翻译缺失时回退干净英文标题
                display = a.get("title_cn") or _clean_title(a["title"])
            lines.append(f"{i}. [{display}]({a['url']})")
        lines.append("")

    lines.append("---")
    lines.append(f"*自动生成于 {now}*")
    return "\n".join(lines)


# ========== 主流程 ==========

def main():
    translate_enabled = bool(_DEEPSEEK_API_KEY)
    if translate_enabled:
        print("🌐 已启用 DeepSeek 标题翻译")
    else:
        print("ℹ️ 未设置 DEEPSEEK_API_KEY，跳过翻译，news.md 海外源将显示英文原标题")

    print(f"🚀 开始抓取新闻... ({datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')})")
    print()

    all_data = {}
    for key, config in SOURCES.items():
        all_data[key] = fetch_source(key, config)

    # ===== 翻译阶段：仅海外源（非中文）的英文标题 =====
    title_cn_map = {}
    if translate_enabled:
        overseas_titles = [
            _clean_title(a["title"])
            for key, arts in all_data.items()
            if not SOURCES[key].get("is_chinese", False)
            for a in arts if a.get("title")
        ]
        if overseas_titles:
            print(f"\n🌐 开始翻译 {len(overseas_titles)} 条海外源标题（DeepSeek）...")
            title_cn_map = translate_titles(overseas_titles)
            ok = sum(1 for k, v in title_cn_map.items() if k != v)
            print(f"   翻译完成，成功 {ok} / {len(overseas_titles)} 条")

    # 回填 title_cn 到每条 article
    for key, arts in all_data.items():
        is_chinese = SOURCES[key].get("is_chinese", False)
        for a in arts:
            if is_chinese:
                a["title_cn"] = None  # 中文源不译
            else:
                clean = _clean_title(a["title"])
                a["title_cn"] = title_cn_map.get(clean) or clean  # 失败回退英文

    # 保存 JSON：按生成时间归档到 json/（北京时间，精确到小时）
    # 同一小时内重跑覆盖，视为同一期更新；不再写根目录 news.json
    stamp = datetime.now(BJT).strftime("%Y%m%d_%H")
    json_dir = OUTPUT_DIR / "json"
    json_dir.mkdir(exist_ok=True)
    json_path = json_dir / f"news_{stamp}.json"
    json_data = {
        "updated": datetime.now(BJT).isoformat(),
        "sources": {
            key: {
                "name": SOURCES[key]["name"],
                "name_cn": SOURCES[key]["name_cn"],
                "count": len(all_data[key]),
                "articles": all_data[key],
            }
            for key in SOURCES
        },
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(json_data, f, ensure_ascii=False, indent=2)

    # 保存 Markdown
    md_path = OUTPUT_DIR / "news.md"
    md_content = generate_markdown(all_data)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_content)

    # 统计
    total = sum(len(v) for v in all_data.values())
    print(f"\n✅ 完成！共获取 {total} 篇文章")
    print(f"   JSON: {json_path}")
    print(f"   Markdown: {md_path}")


if __name__ == "__main__":
    main()
