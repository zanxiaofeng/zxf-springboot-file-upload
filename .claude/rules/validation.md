---
paths:
  - "**/src/main/**/*Request.java"
  - "**/src/main/**/*Command.java"
  - "**/src/main/**/*Query.java"
  - "**/src/main/**/*Properties.java"
  - "**/src/main/**/*Service.java"
  - "**/src/main/**/*Handler.java"
  - "**/src/main/**/*Executor.java"
  - "**/src/main/**/*Checker.java"
  - "**/src/main/**/*UseCase.java"
  - "**/src/main/**/*Facade.java"
  - "**/src/main/**/domain/**/*.java"
---
# 参数校验规范

> 本文件定义高频校验职责。验证组、ConfigurationProperties 完整模板、DTO 与 Mapper 锚点、自定义约束模板、Duration 和消息外化细节见 `docs/guides/spring-boot-recipes.md`；存量治理见 `docs/guides/null-check-governance.md`。

## 1. 校验方案选型决策表（语法 vs 语义 vs 不变式）

| 约束场景 | 最佳选型（唯一正确方式）|  劣化写法（禁止）|
|---------|------------|------------------|
| **单字段语法约束**（非空、长度、格式、范围） | DTO / Command / Query `record` 组件上声明 Bean Validation 注解，入口 `@RequestBody @Valid` 触发。**按类型选非空注解，只选一个**：String 用 `@NotBlank`、集合/Map 用 `@NotEmpty`、其余引用类型用 `@NotNull` | 在 Controller / Service 方法体内手写 `if (req.x() == null) throw ...`（NC-001/NC-002）；在参数和字段上重复标注；在 String 上叠 `@NotNull @NotEmpty @NotBlank @Size(min = 1)` |
| **路径 / 简单方法参数** | 参数上的约束注解（如 `@PathVariable @Positive Long id`）；Controller 无需类级 `@Validated`（MVC 内建校验） | 在方法体里手写判断 id 是否为正；给 Controller 多套一层 `@Validated` 代理 |
| **Service 方法约束** | 类级 `@Validated` + 参数/返回值约束（缺少 `@Validated` 时注解被完全忽略） | 只在参数上加注解却不加 `@Validated` |
| **同对象跨字段组合约束**（如 `endTime > startTime`） | 在请求 `record` 内编写无参 **`@AssertTrue` 布尔方法**（前置字段为 `null` 时返回 `true`，交由 `@NotNull` 报错以避免单字段触发两条错误）| 为单次跨字段校验新建一次性自定义注解 + `ConstraintValidator` 类，或把纯语法跨字段判断漏到 Service 层 |
| **Create / Update / Response / Query 四类 DTO** | Create 字段全必填；Update 字段可选且 **`null` = 不更新**；两者字段集或必填性差异 ≥2 处时拆成独立 `Create{Entity}Request` 与 `Update{Entity}Request`；Response 不带校验注解；Query 全可选（锚点见 guide §2.6） | 在单一 DTO 上堆叠多层 `@Validated(Create.class / Update.class)` 分组导致可空契约混乱；Response DTO 带校验注解；查询 DTO 必填 |
| **需查库 / 调下游的业务语义约束**（唯一性、存在性、状态流转、额度） | 在用例层（Service / Handler / Checker）显式查询后 `if + throw new BusinessException(ErrorCode.X)` | **在自定义 `ConstraintValidator` 中注入 Repository/Service 查库**（隐式 DB I/O、破坏事务边界且单测极难 mock） |
| **自定义 constraint** | 校验器的 `isValid` 对 `null` 返回 `true`，把空值交给 `@NotNull` / `@NotBlank`（模板见 guide §2.7） | 可选字段上的自定义校验器报假违规 |
| **嵌套对象与集合元素** | 三级缺一不可：入口 `@Valid`；嵌套字段 **`@Valid @NotNull AddressDTO address`**（`@Valid` 对 `null` 不级联）；容器元素 `List<@NotNull @Valid ItemDTO> items` | 只在外层加 `@Valid` 漏掉嵌套字段/泛型实参，内层约束被静默跳过（NC-007）；`address: null` 穿透校验、落库才 500 |
| **下游返回值 / 消息 payload 等外部输入** | 与 HTTP 入参同等对待：入口处先校验再用，不满足按下游/消息错误处理 | 把下游响应当可信数据直接使用 |
| **非 Spring 管理的 Entity / VO 内部不变式** | 构造器与领域方法入口用 `Objects.requireNonNull` / Spring `Assert`（失败抛 `IllegalArgumentException`/`IllegalStateException`进 500 兜底）| 用 Java `assert` 校验外部输入（生产 `-da` 默认关闭），或在内部私有辅助方法间逐层重复防御性判空 |

## 2. 配置属性与方法级校验防坑（Fail-Fast）

- **收敛散落 `@Value`**：同一前缀 ≥3 个配置项时，**禁止散落 `@Value` + 使用处手写判空**（NC-014），统一建模为 `@Validated @ConfigurationProperties("...")` record 启动期 Fail-Fast。
- **四大静默失效陷阱**：① `@ConfigurationProperties` 类与含参约束的 Service 类**必须加 `@Validated`**，否则字段/参数注解被完全忽略；② **Spring Boot 3.4+ 起嵌套配置对象缺 `@Valid` 会被静默跳过**；③ `Duration` 字段用 `@DurationMin`/`@DurationMax`（禁 `@Min`/`@Max`）；④ 分组校验 `@Validated(Create.class)` 时嵌套对象需 `@ConvertGroup(from = Default.class, to = Create.class)`，否则嵌套对象的 Default 组约束被跳过（细则见 guide §2.2）。
- **默认值纪律**：关键配置（下游地址、密钥、数据源）**禁止给默认值掩盖缺失**；有合理默认的可选项用构造器 `@DefaultValue("...")`；禁止在配置 record 的 compact constructor 中用 `Assert` 替代注解。
- **负面测试**：公开契约按声明的约束写负面测试与边界用例。约束因缺 `@Valid` / `@Validated` 被静默跳过时测试照样全绿，探针清单见 `docs/guides/testing.md` §1.3。

## 3. 消息外化与代码锚点

正式代码的校验消息统一使用 `{domain.field.constraint}` 消息键并维护在 `src/main/resources/ValidationMessages.properties`（客户端定位错误依赖 `ApiResponse.errors[].field` 与 `code`，不依赖本地化文本）：

```java
@Validated @ConfigurationProperties("app.{feature}")
public record {Feature}Properties(
        @NotBlank String baseUrl, // 关键配置：不给默认值，缺失即启动失败
        @DefaultValue("3s") @DurationMin(millis = 100) Duration connectTimeout,
        @Valid @DefaultValue Pool pool) { // 嵌套 record 必加 @Valid
    public record Pool(@Min(1) @Max(200) @DefaultValue("50") int maxTotal) { }
}
```
