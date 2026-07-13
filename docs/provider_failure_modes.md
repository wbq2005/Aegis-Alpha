# Provider failure modes

| Failure | Recorded result | Caller behavior |
|---|---|---|
| Optional package missing | provider health `UNAVAILABLE` | `auto` 尝试下一 provider；显式 provider 失败 |
| Tushare token missing | health `UNAVAILABLE` | 不影响离线测试或 AKShare |
| Tushare permission/points | `ProviderPermissionError` + failed fetch audit | 不伪装成功，不泄露 token |
| Timeout | `ProviderTimeoutError` + failed fetch audit | 有界重试后失败 |
| Temporary network error | error class + retry count | 指数退避，最多配置次数 |
| Missing/renamed column | `ProviderSchemaError` + `PROVIDER_SCHEMA_MISMATCH` | 保存 raw；normalized 不写入 |
| Invalid field type | schema mismatch quality issue | 整批失败，不返回半截成功 |
| Offline cache miss | `OfflineCacheMissError` | 不发网络请求 |
| Cross-source conflict | `CROSS_SOURCE_CONFLICT` | 保留双方、标记 `CONFLICT`、不平均 |

所有请求参数先生成脱敏 fingerprint。token 不进入 request parameters、raw 文件、日志或异常审计。`force-refresh` 创建新的不可变内容版本，而非覆盖旧 raw。
