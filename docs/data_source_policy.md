# Data source policy

## Source hierarchy

1. 交易所、监管机构和法定信息披露平台。
2. 结构化 provider（AKShare、可选 Tushare）。
3. 媒体和非官方来源（Phase 2 不接入）。

## AKShare

AKShare 是免费研究原型的主 adapter。它聚合多个公开站点，接口和字段可能随上游网页变化。AegisAlpha 只允许 `packages/data_core/providers/akshare.py` 接触 AKShare 返回结构，并在边界执行 schema 与类型校验。

AKShare 项目或 Python 包的开源许可不等于获得其上游金融数据的缓存、商业使用或公开再分发权。公开网站上线前必须逐项核对上游条款。参考：<https://akshare.akfamily.xyz/>。

## Tushare

Tushare 是可选交叉验证 provider。`TUSHARE_TOKEN` 只从环境变量或 `.env` 读取。接口权限、积分和频率取决于用户账户，系统不假设任何接口免费。当前仅实现交易日历最小适配。参考：<https://tushare.pro/document/2?doc_id=26>。

## Announcements

公告 adapter 使用 AKShare 的巨潮资讯公告查询端点。系统只保存代码、标题、日期精度发布时间、分类、内容哈希和官方链接；不保存或再分发公告正文。日期精度不足时，`known_at` 保守取抓取时间。

## CSI 300 history

AKShare `index_stock_cons` 是“最新成份”接口。当前版本仅保存抓取日的 current snapshot，并明确输出 `only_current_snapshot` warning。接口中的“纳入日期”不会被解释为完整、无缺口的历史成员区间。没有可靠来源时，系统不宣称支持沪深 300 历史成分。

## Production warning

当前数据基础设施适合工程验证和研究，不适合直接驱动真实资金。真实投资前仍需更高质量、许可清晰的数据源以及人工核验。
