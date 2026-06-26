# news-daily

每日抓取路透、彭博、华尔街日报等海外财经媒体的铝业相关头条，用 DeepSeek 将英文标题翻译为中文，生成可读的静态新闻页。

## 线上页面

- **GitHub Pages**：<https://jumper226.github.io/news-daily/>，每天北京时间 07:05 / 15:05 / 21:05 自动更新（展示最新一期）。

## 数据文件

- `json/news_YYYYMMDD_HH.json` — 结构化 JSON，按生成时间（北京时间，精确到小时）归档；海外源含 `title` 原文与 `title_cn` 中文标题
- `html/news_YYYYMMDD_HH.html` — 与 JSON 同名配对的新闻页（按小时归档）
- `dist/index.html` — GitHub Pages 入口，内容为最新一期（每次构建覆盖）
- `news.md` — Markdown 摘要（根目录，最新一期）

## 自动化（GitHub Actions）

`.github/workflows/news.yml` 在北京时间 07:05 / 15:05 / 21:05（对应 UTC 23:05 / 07:05 / 13:05）自动执行：抓取 → 翻译 → 生成归档与 Pages 入口 → 部署到 GitHub Pages。也可在 Actions 页面手动触发（`workflow_dispatch`）。

首次部署前需在仓库设置：

1. **Settings → Secrets and variables → Actions** 新增 secret `DEEPSEEK_API_KEY`
2. **Settings → Pages → Source** 选择 *GitHub Actions*

## 本地运行

抓取海外源（Google News）需海外网络，本地（大陆）运行需先开代理；翻译用 DeepSeek（国内可直连，脚本已用独立 opener 隔离代理）。

```bash
# Windows（Clash/V2Ray 本地 HTTP 代理端口，按实际改）
set HTTPS_PROXY=http://127.0.0.1:7890
set HTTP_PROXY=http://127.0.0.1:7890
set DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxx
python fetch_news.py      # → json/news_<北京时间小时>.json + news.md
python build_html.py      # → html/news_<同名时间戳>.html + dist/index.html
```

- **代理**：仅用于抓取海外源。DeepSeek API 国内可直连，脚本内部已用独立 opener 隔离，不会走代理。
- **翻译**：未设置 `DEEPSEEK_API_KEY` 时自动跳过翻译，海外源显示英文原标题，不报错。

依赖：`pip install -r requirements.txt`（或 `pip install feedparser`）。仅支持 HTTP 代理；SOCKS 代理需先 `pip install pysocks` 并把前缀改成 `socks5h://`。
