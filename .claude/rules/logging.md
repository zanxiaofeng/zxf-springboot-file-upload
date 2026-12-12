---
paths:
  - "**/src/main/**/*.java"
  - "**/logback*.xml"
---
# Logging Conventions

> 本文件定义生产代码日志与脱敏强约束；MDC Filter、结构化日志 YAML 与完整脱敏实现见 `docs/guides/spring-boot-recipes.md` §3。

## 1. SLF4J 与异常日志契约

- 统一使用 Lombok `@Slf4j` 与 `{}` 占位符且数量匹配；ERROR 日志必须把异常对象作为最后一个参数（禁止只打 `ex.getMessage()`）。
- 普通参数无需 level guard；昂贵构造的 DEBUG 参数（如 `toJson()`）先判断级别。
- 一次异常只在最终处理点记录一次（遵守 `exception-handling.md`），禁止“log 后原样再抛”。

| Level | 用途 |
|-------|------|
| ERROR | 未预期、需告警的失败；附完整异常对象 |
| WARN | 可预期业务拒绝、降级、重试；通常不附业务异常堆栈 |
| INFO | 有审计/运维价值的业务事实与生命周期，不记录每个普通步骤 |
| DEBUG | 诊断上下文；生产默认关闭 |

## 2. MDC Trace ID 与敏感数据脱敏

- 每个请求由 Servlet Filter 注入 MDC `traceId` 并写入响应头 `X-Trace-Id`（`GlobalExceptionHandler` 同样返回）；上游值按 `[A-Za-z0-9_-]{8,128}` 白名单校验，不合法则重新生成；MDC 必须在 `finally` 中清理。logback pattern 含 `%X{traceId}`：`%d{ISO8601} [%thread] %-5level %logger{36} [traceId:%X{traceId}] - %msg%n`。
- 异步/虚拟线程场景必须验证 MDC 传播，不能假设 ThreadLocal 自动继承。
- 密码、密钥、token、Cookie、Authorization、银行卡、证件号、健康信息等严禁原样进入日志、异常消息或请求/响应体；外部调用只记录 method、已脱敏 URI、状态码与耗时。
- 脱敏统一调用 `MaskUtils`（`MaskUtils.mask(val, prefix)` / `MaskUtils.maskMiddle(val, prefix, suffix)` / `MaskUtils.maskAll(val)`，对 null 或长度不足安全返回 `"***"`；按类型的用法见 guide §3.3），**禁止在调用点散落手写 `substring`**。
- 生产结构化日志只使用 Spring Boot 4 原生支持的 `ecs` / `gelf` / `logstash` 格式 id（`json` 非合法 id 会被静默忽略）。
