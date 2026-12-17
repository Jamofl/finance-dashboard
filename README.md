# finance-dashboard

投资助手每日看板（静态页面，GitHub Pages 托管）。仅包含公开信息，不含任何个人持仓。

- `index.html`：今日一课 / 今日要闻 / 市场大盘
- `knowledge.html`：知识点大全
- `lessons.js`：每日一课内容库（按日期轮换）
- `scripts/update_data.py` + `.github/workflows/update-data.yml`：每天北京时间 07:30 抓取行情和要闻，写入 `data/*.json`

以上内容仅供学习参考，不构成投资建议。
