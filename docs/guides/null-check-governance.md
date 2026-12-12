# 判空治理手册（NC 规则与改造执行）

> **按需查阅：** 本手册用于**存量代码判空治理与评审扫描**——分层校验职责模型、NC-001~NC-014 坏味道规则表、改造顺序与验收。具体机制规范以各 core 规则为准：声明式/命令式校验见 `validation.md`，异常出口见 `exception-handling.md`，Optional/Null 安全/Lombok 见 `java-coding-standard.md`，DDL 约束见 `db-conventions.md`。

## 1. 分层校验职责模型

每层只校验职责内的约束，层间以契约为信任边界，**不重复设防**：

| 层级 | 校验职责 | 主要手段 |
|------|---------|---------|
| Controller 边界层 | 入参格式与非空 | Bean Validation 注解 + `@Valid` 级联 |
| 配置边界层 | 启动期配置校验 | `@ConfigurationProperties` + `@Validated` |
| Service 入口层 | 业务前置条件 | 方法级校验 / Spring `Assert`；语义校验抛业务异常 |
| Service 内部/领域层 | 不重复判空，依赖契约 | JSpecify `@NullMarked` + VO 紧凑构造器 |
| 持久层 | 最终一致性兜底 | DB `NOT NULL`/唯一约束 + 实体注解 |

**落地原则：** 边界校验注解化、内部校验断言化、空值语义静态化（JSpecify）、错误响应标准化（唯一 `GlobalExceptionHandler` 出口）。

## 2. 类谱系扫描地图

先按类名后缀、包结构与注解识别类类型，再定位坏味道——**未命中任何类类型的类，默认不引入新的判空分支**：

| 类类型 | 典型判空坏味道 | 归属治理 |
|--------|--------------|---------|
| Controller | 手写 if-null 校验 DTO，消息逐字拼接 | NC-001 |
| DTO↔Entity Mapper | 逐字段 if-null 拷贝 | 值对象 + Mapper 纪律 |
| 工具类/Helper | 入口防御性判空后 `return null`，空语义含糊 | Optional 返回 / 契约式设计 |
| 领域对象与实体 | getter 链深层判空、防御性副本 | NC-011 |
| 消息消费者/定时任务/事件监听 | payload 与上下文手工判空 | `Assert` + 异常通道 |
| 远程调用客户端封装 | 响应体多层嵌套判空 | Optional 链 / 边界翻译 |
| 配置读取处 | 散落 `@Value` + 使用处判空 | NC-014 |
| 函数式管道 | map 链中 if-null 短路 | Optional / Stream 规范 |

## 3. NC 坏味道识别规则表（NC-001 ~ NC-014）

「检测模式」为正则级或 AST 级特征，可实现为扫描脚本（grep/semgrep/AST 插件）。严重级：**高** = 语义错误或缺陷；**中** = 可维护性；**低** = 规范性。

| 编号 | 检测模式 / 代码特征 | 治理目标 | 严重级 |
|------|--------------------|---------|-------|
| NC-001 | Controller 方法体内对 `@RequestBody` 参数 `== null`/`isEmpty` 判断后接 `throw` | 迁移到 DTO Bean Validation | 高 |
| NC-002 | 同一方法体内连续 ≥3 条 `if(...== null/isEmpty/isBlank...) throw` | 注解化或 `Assert` 链 | 高 |
| NC-003 | `== null \|\| "".equals(`、`.length() == 0`、`.trim().isEmpty()`、`.equals("")` | `StringUtils.hasText` | 中 |
| NC-004 | `== null \|\| x.size() == 0`、`== null \|\| x.isEmpty()`（集合/Map） | `CollectionUtils.isEmpty` | 中 |
| NC-005 | 同一参数在 Controller 与下游 Service 中重复 null 检查 | 分层职责：保留入口一处，删除重复判空 | 中 |
| NC-006 | `@NotNull` 标注 String 字段/record 组件且业务语义明确要求非空白（消息键或文案含 `notBlank`/`非空白`/`不能为空白`） | 改 `@NotBlank` | 高（语义错误） |
| NC-007 | 自定义 DTO 字段/集合元素与 `@RequestBody` 形参上均无 `@Valid` | 补 `@Valid`（字段级 + `List<@Valid DTO>`） | 高（缺陷） |
| NC-008 | 无 `@RestControllerAdvice`；或 catch 块返回 500、`printStackTrace()`、`e.getMessage()` 直返前端 | 全局异常处理 + `ApiResponse` 信封 | 高 |
| NC-009 | `Optional` 出现在实体/DTO 字段、方法形参等成员位置（Controller 的 `@RequestParam` / `@RequestHeader Optional<T>` 入参除外——Spring MVC 原生解包） | 字段改普通类型 + `@Nullable`；仅保留返回值用法 | 中 |
| NC-010 | 异常中文字面量消息全仓库 ≥5 处且无 `ValidationMessages.properties` | 消息外化（`docs/guides/spring-boot-recipes.md` §2.4） | 低 |
| NC-011 | 同一表达式内 ≥3 级 getter 裸链且无 null 防护 | Optional 链 / 值对象 / Null Object | 中 |
| NC-012 | Service 作为**独立信任边界**时（被非 HTTP 入口调用或对外发布）：`public` 方法参数无约束注解、类无 `@Validated`，且方法体首段无 `Assert`。仅被已校验入口调用的内部 Service 不算——层间以契约为信任边界，不重复设防 | 方法级校验或 `Assert` | 中 |
| NC-013 | 实体列 `nullable = false` 而对应 DTO 字段无 `@NotNull`/`@NotBlank`；或 DDL `UNIQUE` 而代码无任何查重 | 三层对齐（`db-conventions.md`） | 中 |
| NC-014 | `@ConfigurationProperties` 类缺 `@Validated`，或字段无约束注解；同前缀散落 `@Value` ≥3 处且使用处手工判空；嵌套配置对象字段缺 `@Valid` 一并命中 | `docs/guides/spring-boot-recipes.md` §2.3 | 高 |

> NC-005 与 NC-013 为跨文件规则，需全仓库索引或人工评审；严重级决定修复优先级而非改造顺序。

### 可执行候选扫描（有限子集）

```bash
python3 scripts/agent-skills/scan_null_check.py <Java文件或目录> [更多路径...]
```

脚本使用 Python 标准库，由安装器写入项目内固定路径，输出 `{file}:{line} [NC-XXX] 候选说明`。当前覆盖 **NC-003、NC-004、NC-008、NC-009、NC-014 的“@ConfigurationProperties 类缺 @Validated”局部子集，以及 NC-006 的高置信子集**：只有 @NotNull String 字段的消息键/文案明确要求非空白时才报告 NC-006，普通“不能为空”不一刀切。NC-009 支持带参和嵌套注解的方法参数，`@RequestParam` / `@RequestHeader` 的 `Optional` 入参已豁免；集合/字符串组合判空仅在可识别局部类型时报告。其余 NC 项仍须按上表和实际控制流人工核查。

**脚本命中不是缺陷结论，零命中也不代表治理完成。** 不得把候选直接批量替换；逐项确认语义、测试和跨文件约束后再修改。

## 4. 改造顺序与安全约束

**排序逻辑：全局异常出口是所有校验改造的安全网，必须先就位**——注解校验抛出的是 `MethodArgumentNotValidException` / `HandlerMethodValidationException`，没有对应 handler 就会落 500。同理，注解先就位再删手工判空，不留校验空洞的窗口。

| 顺序 | 动作 | 关联 NC | 风险控制 |
|------|------|---------|---------|
| ① | 全局异常出口统一（`@RestControllerAdvice` + `ApiResponse`），覆盖全部校验异常类型 | NC-008 | 先建全局 handler 再改校验；新异常类型不得落入兜底 500 |
| ② | Controller 手写判空迁移到 DTO Bean Validation（`@NotBlank` 修正、补齐 `@Valid` 级联） | NC-001/002/006/007 | 先补 API 测试断言 400 契约，再改写校验；按实体分 PR |
| ③ | 配置属性注解化：散落 `@Value` 收敛为 `@ConfigurationProperties` + `@Validated`，补嵌套 `@Valid` | NC-014 | 校验失败即启动 fail-fast，需灰度验证各环境配置齐全；按配置类分 PR |
| ④ | 删除 Controller 体内残留的手工判空（**仅删除已被 ② 覆盖的部分**）与跨层重复判空 | NC-001/005 | 逐方法 diff 核对“删除的每条判断都有对应注解”，防止校验空洞 |
| ⑤ | 内部判空收敛（Optional 契约、工具统一、getter 链治理） | NC-003/004/009/010/011/012 | 机械替换先行，行为变更（Optional 边界、Null Object）单独评审 |
| ⑥ | DB 约束三层对齐 | NC-013 | 只补代码注解或经 Flyway 迁移补 DDL 约束；已合并 migration 不得修改 |

**安全约束：** 每步先补/确认测试再改代码；一个 PR 只做一类改造；禁止整文件回滚丢弃同文件中无关修改；跨层删除重复判空时先确认入口校验已覆盖。**异常类型变化是破坏性变更**：手工 `if-throw IllegalArgumentException` 改成注解校验后，异常类型随之改变——改造前全局检索 `catch`、`@ExceptionHandler`、`assertThrows` 及错误码契约，确认经 `GlobalExceptionHandler` 转换后对外的 `ApiResponse` 结构不变。

## 5. 验收 Checklist

- [ ] 扫描器支持项已逐条人工确认；其余 NC 项已按适用控制流核查，命中项清零或登记为例外（含理由与复审日期）
- [ ] API 测试覆盖：400（格式/嵌套/分组）、404、409；无业务意义的状态码不机械凑数；边界探针清单见 `docs/guides/testing.md` §1.3
- [ ] 配置探针：故意缺失或注入非法值，确认启动 fail-fast 且 FailureAnalyzer 指向具体属性（NC-014）
- [ ] DB 约束抽查：改造涉及字段在 DDL 中均有对应 `NOT NULL`/长度/唯一约束（NC-013）
- [ ] 全量测试通过；无新增 `@DirtiesContext`；工具类形态与 static-import 用法符合项目统一约定

## 6. Agent Prompt 模板（按需使用）

```
【任务】对 <模块/包> 执行判空治理
【依据】NC 规则表（NC-001~NC-014，见 docs/guides/null-check-governance.md §3）
【步骤】1) 按类谱系（§2）扫描并列出命中清单（文件:行号 + NC 编号）
       2) 按 §4 顺序逐类改造，每类一个独立提交
       3) 每步先补测试再改代码，改后运行项目验证命令
【约束】不改动与 NC 无关的代码；不整文件回滚；机制细节以 core 规则为准
【验收】按 §5 Checklist 输出逐项结果；未执行项明确标注原因
```

## 7. 高频误区速查（评审用）

| 误区 | 正确做法 |
|------|---------|
| 所有字段一律 `@NotNull` | 按业务语义逐字段判定，可空字段留空或 `@Nullable` |
| `try-catch NullPointerException` 代替判空 | 入口显式校验 + 契约式设计，NPE 只代表 bug |
| 认为 `@Valid` 与 `@Validated` 可互换 | `@Valid` 级联；`@Validated` 分组与激活（`docs/guides/spring-boot-recipes.md` §2.1） |
| 多分组堆在一个 DTO 上 | 字段集差异大时优先拆 DTO |
| `Optional.get()` 裸调 / `isPresent()+get()` | `orElseThrow(() -> new BusinessException(ErrorCode.{ENTITY}_NOT_FOUND, id))` 或 `map`/`orElseGet` 链 |
| 项目内混用多套判空工具类 | 固定一套：Spring 自带 > commons-lang3 > Guava，过渡期一次性替换 |
| 嵌套配置属性不加 `@Valid` 也会被校验 | Boot 3.4+ 起嵌套属性被静默跳过，必须 `@Valid`（NC-014） |
| 用 `@Value` 散落注入配置 + 使用处判空 | 收敛 `@ConfigurationProperties` + `@Validated`，启动 fail-fast（NC-014） |
| 默认值掩盖关键配置缺失 | 关键配置不给默认值，缺失即 fail-fast（`docs/guides/spring-boot-recipes.md` §2.3） |
| DB 约束与代码注解不一致 | 三层对齐；DDL 更严时补 DTO 注解而非放松 DDL（NC-013） |
