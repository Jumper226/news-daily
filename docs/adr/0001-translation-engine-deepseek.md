# 翻译引擎：海外源标题采用 DeepSeek

海外源（路透、彭博、WSJ 等）经 Google News 聚合抓取，标题为英文，需要翻译成中文呈现。我们选用 **DeepSeek**（OpenAI 兼容 API），模型 `deepseek-v4-flash`（轻量快速版，支持 `json_object` 响应模式），批量翻译标题。

## 考虑过的选项

- **智谱 GLM**：与现有 GLM 生态一致、有免费轻量模型、中文质量好——强备选，未来可平替。
- **DeepL Free**：新闻翻译质量高，但 Free 版有 QPS/用量限制（CI 批量易触发限流），且大陆访问需代理。
- **Google 网页端点（googletrans 库）**：免费无 key，但非官方、不稳定，GitHub Actions 中极易失败。
- **Google Cloud Translation API**：官方稳定，但 $20/百万字符需付费，且大陆访问需代理。

## 理由

金融新闻标题含大量术语与缩写（Fed、ECB、MBS），传统机器翻译在质量与一致性上不足；DeepSeek 极便宜（约 ¥1–2/百万 token）、OpenAI 兼容、质量足以处理金融术语，CI 可直接调用。

## 后果

- 需配置 `DEEPSEEK_API_KEY`（CI 入 GitHub Secrets，本地 `set`）；无 key 时跳过翻译、`news.md` 回退英文，不报错。
- DeepSeek 偶发抖动/限流时：单条翻译失败 → 重试 2 次 → 仍失败则该条回退英文原文。
- 换引擎成本低：走 OpenAI 兼容接口，未来切 GLM 只需改 `base_url` 与 key。
- 切模型成本低：`v4-flash`（快、省）与 `v4-pro`（更强）间切换只需改 `DEEPSEEK_MODEL` 常量，调用方式不变。
