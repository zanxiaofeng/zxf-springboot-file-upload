# Code Review Guide

> **按需查阅：** 代码评审 / 评审子代理执行时阅读（本指南不随编码自动注入）。本文件是 Code Review 的**唯一流程、checklist 与输出契约来源**；评审 agent 不另建一套流程。具体规则仍由各专题文件定义，本指南只汇总审查要点并指向对应规范。

## 1. Review Modes

### 增量模式（默认）

- 适用于日常代码变更。以用户提供的文件、提交范围或 `git diff` 确定候选范围，并记录实际比较的版本。
- diff 只用于定位；每个变更文件都要读全文，并按验证结论需要读取调用方、实现、测试和配置。
- 只应用与目标架构和变更区域相关的规则，不把其他架构变体的约定强加给项目。

### 全量模式（仅用户显式要求）

- 记录用户指定的模块、文件或版本范围；范围不清时先澄清，不得自行把“全量”扩大为整个仓库。
- 按项目主指令和规则索引，通读本次适用的全部规范与指南**全文**。不得只凭标题、摘要或记忆评审；规范不存在时明确证据边界，不虚构出处。
- 通读任务范围内全部目标文件，包括主代码、测试以及适用的 YAML、SQL、POM、CI 配置；再按需读取关联文件。**禁止只看 diff、禁止抽样，也不得静默缩小为增量评审。**

## 2. Evidence and Validation

1. 先阅读 `architecture.md` 及本指南，再按涉及区域阅读适用的 core 规则和 guides；使用目标项目的实际安装路径。
2. Grep、静态搜索和 pattern 只用于定位候选。每项发现都必须通过实际控制流、数据流、配置或测试证据确认。
3. 区分正确性缺陷、明确违反项目规则与个人风格偏好；只报告前两类，不为凑数制造问题。
4. 环境允许时运行与范围相关的测试或检查，记录准确命令和结果；未执行的项标为 `NOT RUN` 及原因。不得根据文件存在或测试数量估计覆盖率、声称测试通过。
5. 区分改前既有失败与本次变更引入的失败；必要时用改前版本建立基线，不修改无关代码追求表面全绿。

## 3. Findings and Output

### Summary

- **Verdict：** Approve / Request Changes / Needs Discussion / Insufficient Evidence
- **Mode and scope：** 增量或全量；版本、模块和文件范围
- **Rules checked：** 实际读取并应用的规则与指南
- **Validation：** 实际命令、结果，以及 `NOT RUN` 项

### Findings

按 High / Medium / Low 分级并连续编号。每项必须包含：

- `{file}:{line}`；
- 具体输入或状态、错误结果及影响构成的失败场景；
- 对应的已安装规则、指南条款或正确性依据；
- 最小修复方向。

没有依据的问题不报告；拿不准的明确标为待确认，不伪装成确定缺陷。

### Coverage

列明已应用的 checklist 领域、已核范围和未检查项。不机械罗列全部符合项；没有发现时如实说明，不添加虚构指标或赞美。

## 4. Authorization and Post-fix Verification

- 评审默认只读，不修改代码。只有用户明确指定发现编号、级别或授权修复后，才进入修复阶段。
- 修复由主 coding agent 执行；只读 reviewer 不因为合并了评审流程而获得写权限。
- 修复后按项目主指令记载的完整验证命令复验并报告是否全绿；多模块、多装配或多 profile 项目分别验证，给出测试数变化和未执行项。既有失败必须有改前证据并单独说明。
- 修复完成后按原发现逐项复核关闭；可用独立 reviewer 时优先进行关闭复核，避免只凭修复者自述判定通过。

***

## Checklist

### 架构与分层（→ `architecture.md`）
- [ ] 分层与依赖方向是否符合所选架构变体的依赖规则表（入口 → 用例/服务 → 领域/持久化）？
- [ ] Domain 层框架依赖是否限定在登记清单内（Jakarta Persistence、Spring Data 分页类型、`Assert`、`HttpStatus` 等，以 architecture.md 登记为准）？
- [ ] Repository / 下游 Client 的位置与形态是否符合变体约定（端口式：内圈接口 + infrastructure 实现；具体类架构：`@Repository` / Client 具体类，无单实现预抽接口）？
- [ ] 入口（Controller）是否只注入变体约定的用例入口，未跨层直连 Repository / Client / 技术类？
- [ ] 模块化单体：跨模块调用是否仅经公开契约（`api` Facade / 公开事件），无跨模块 internal 依赖与跨模块 JOIN？
- [ ] 垂直切片：切片之间是否无互调，共享抽取是否由真实复用驱动？

### Java 编码规范（→ `java-coding-standard.md`）
- [ ] 公开契约（Port/UseCase/Facade）与复杂领域规则是否有解释意图和边界的 Javadoc，且不存在复述签名的腐化注释？
- [ ] 构造器注入（`@RequiredArgsConstructor`），无字段 `@Autowired`？
- [ ] DTO 是否用 record，重复校验/运算逻辑是否提取为不可变 record VO？
- [ ] `Optional` 默认值涉及方法调用或对象创建时是否使用延迟求值的 `orElseGet(() -> ...)` 而非急切求值的 `orElse(...)`？
- [ ] 判空与集合工具是否统一（`StringUtils.hasText`、`CollectionUtils.isEmpty`、`List.copyOf`、`getFirst/getLast`），Stream 嵌套是否 ≤ 2 层？
- [ ] Lombok `@Data` 是否避开 JPA Entity？Lombok `@NonNull` 是否未用于 DTO/入参校验？
- [ ] 聚合内集合是否经领域方法维护，未对外暴露可变集合引用？跨对象协作是否用意图方法而不是逐级 getter 链？`Collectors.toMap` 是否提供了 merge 函数？
- [ ] 异常链是否保留 cause？

### OO 设计约束（→ `java-coding-standard.md`）
- [ ] 是否优先卫语句、分支嵌套不超过 2 层，且未为消灭简单 `else` 引入难读抽象？
- [ ] 扩展点是否在同类分支第二次出现后才引入，没有为想象的变化预抽接口 / 策略类？接口是否按能力拆分，未用 `UnsupportedOperationException` 充当存根？
- [ ] 是否无自造缩写（强制）？
- [ ] 领域 Entity 是否通过领域方法操作状态，且不存在 Service 层「取属性 → `if` 判断 → 调 setter 改状态」的 Feature Envy 坏味道？

### 依赖与功能分配（→ `java-coding-standard.md` / `architecture.md`）
- [ ] 用例代码是否只依赖分层契约（端口或具体类，随变体），无 `new` 具体实现、无直接注入 JpaRepository/RestClient？
- [ ] 新增策略/副作用是否走扩展点（`sealed + switch` 穷尽匹配 / `Map<Type, StrategyBean>` 查表 / Domain Event），而非修改既有 if-else 链（OCP）？
- [ ] 接口实现是否满足契约：不强化前置条件、不弱化后置条件、不抛未声明异常（LSP）？
- [ ] 是否无胖接口强迫空实现（ISP）、无跨层穿透调用如 Controller→Repository（LoD）？

### API 设计（→ `api-conventions.md`）
- [ ] Controller 是否依赖变体约定的用例入口（UseCase 端口 / ApplicationService / Service / Handler）？单实现是否无 Impl 后缀、未强抽接口？
- [ ] Controller 是否无业务逻辑？
- [ ] 所有端点返回 `ResponseEntity<ApiResponse<T>>`（DELETE 除外：204 No Content 无响应体；POST 201 含 `Location` 头）？
- [ ] URL 模式是否遵循 `/api/v{version}/{resource-plural}` RESTful 风格，且未在 `@PageableDefault` 上杜撰不存在的 `maxPageSize` 属性？
- [ ] 列表入口是否只接 `Pageable`，没有收裸 `page`/`size` 再手写 `PageRequest.of`（size 无上限）？新版本是否新增 Controller 类而不是在类内判断版本？
- [ ] `@PathVariable` ID 是否标注 `@Positive`？

### Service 层（→ `service-conventions.md` / `architecture.md`）
- [ ] 事务是否位于变体定义的用例入口，类级只读+写覆盖或方法级风格在项目中统一？
- [ ] 被编排的 Executor/Checker/Repository/Mapper 是否未另开事务？
- [ ] 事务方法内是否无下游 HTTP/SFTP 等耗时调用？
- [ ] 更新操作（Update/PATCH）是否先 `findById` 加载受管实体再调领域方法，而未通过 `new Entity()` 覆盖未传字段与 `@Version`？
- [ ] 集合/批量处理是否用 `findAllById`/`IN` 转 `Map` 关联，而未在 `for/stream` 循环内逐条调 `repository.findById()` 或下游？
- [ ] Mapper 是否 `@Component` + 手动映射（不用 MapStruct）且不查库补数据？
- [ ] Update 请求的 `null` 是否按“不更新”处理，未把未传字段清空？分页转换是否用 `page.map`？
- [ ] 监听相位是否匹配语义（同事务用同步 `@EventListener` / `BEFORE_COMMIT`，副作用用 `AFTER_COMMIT`）？
- [ ] 并发写是否用条件 UPDATE、唯一约束兜底或幂等键，而不是读-改-写？

### 参数校验（→ `validation.md`）
- [ ] DTO 字段是否用 Bean Validation 注解（而非手动 `Assert`），同对象跨字段校验是否用 `@AssertTrue` 方法，需查库的语义校验是否归用例层（未塞入 `ConstraintValidator`）？
- [ ] Controller 是否用 `@Valid` / `@Validated` 触发验证？
- [ ] 嵌套对象与集合泛型实参是否加了 `@Valid` 级联验证？
- [ ] 嵌套对象是否为 `@Valid @NotNull`（`@Valid` 对 `null` 不级联）？非空注解是否按类型只选一个（String `@NotBlank`、集合 `@NotEmpty`）？分组校验时嵌套对象是否加了 `@ConvertGroup`？
- [ ] 下游返回值、消息 payload 是否先校验再用，未被当作可信数据？
- [ ] `@ConfigurationProperties` 类是否加了 `@Validated`，嵌套配置对象是否加了 `@Valid`？
- [ ] `Optional` 是否仅用于方法返回值（未用作字段/参数）？（→ `java-coding-standard.md`）
- [ ] Null 安全是否使用 JSpecify 契约、Optional 返回与边界校验，且无逐层重复判空？（→ `java-coding-standard.md` / `validation.md`）
- [ ] String 字段是否用 `@NotBlank` 而非 `@NotNull`、嵌套配置是否加 `@Valid`？（NC-006/NC-014 → `docs/guides/null-check-governance.md` §3）

### 异常处理（→ `exception-handling.md` / `docs/guides/spring-boot-recipes.md`）
- [ ] 业务错误是否全部通过唯一 `BusinessException` + `ErrorCode` 模式表达？
- [ ] 新增错误是否只新增 `ErrorCode` 枚举值（而非新异常类）？
- [ ] Controller 是否零 try-catch？
- [ ] 兜底 500 是否固定文案、不回显 `ex.getMessage()`？
- [ ] `AccessDeniedException` 是否有显式 handler？
- [ ] 错误响应中敏感字段是否脱敏？
- [ ] Entity 领域方法里的业务拒绝是否抛 `BusinessException`（而不是 `Assert` / `IllegalStateException` 落 500）？是否用 `catch (BusinessException)` 做控制流或兜底默认值？
- [ ] 是否启用了 `spring.mvc.problemdetails.enabled`，或继承了未逐个覆写的 `ResponseEntityExceptionHandler`（两种错误体并存）？
- [ ] 无调用方的入口（`@Scheduled` / Consumer / 监听器）是否静默吞异常？事务内是否吞掉了已导致 rollback-only 的异常？

### 数据库（→ `db-conventions.md` / `db-migration.md`）
- [ ] DB 变更是否有 H2/MySQL 兼容的 Flyway migration（金额用 `DECIMAL`、可变表含 `version BIGINT DEFAULT 0 NOT NULL`、无 `ENGINE=InnoDB` 等专属语法）？
- [ ] 所有可变实体是否有 `@Version`？
- [ ] 所有 `@ManyToOne` / `@OneToOne` 是否显式声明了 `fetch = FetchType.LAZY`（防默认 EAGER）？
- [ ] 带 `Pageable` 分页的查询是否避免了直接 `JOIN FETCH` 一对多集合（防 Hibernate `HHH90003004` 内存分页 OOM）？生产配置是否关闭了 `spring.jpa.open-in-view: false`？
- [ ] 枚举持久化是否用 `@Enumerated(EnumType.STRING)`？
- [ ] 时间戳是否用 `@PrePersist` / `@PreUpdate` + `OffsetDateTime`？
- [ ] 已合并的 migration 是否未被修改？
- [ ] DTO ↔ Entity ↔ DDL 三层约束是否对齐（NOT NULL、长度、唯一；NC-013）？
- [ ] 生产配置是否开启 `hibernate.query.fail_on_pagination_over_collection_fetch`，让分页 + 集合 JOIN FETCH 直接失败？
- [ ] `@OneToOne` 在 `mappedBy` 一侧声明 LAZY 是否实际无效？是否已改为只存外键 ID？
- [ ] 时间列是否带 `(6)` 精度？是否存在超过 2038-01-19 的日期写进 MySQL `TIMESTAMP`？MySQL 专属脚本是否误放在默认 `locations` 的子目录（H2 测试也会执行）？

### 下游集成（→ `docs/guides/downstream-conventions.md`）
- [ ] 下游 Client 的位置与形态（接口 + 实现 / 具体类）是否符合 architecture.md 的归属约定？
- [ ] 有下游交互的 API 测试是否按项目既有模式使用 WireMock 验证请求与调用次数；未预置 MockFactory/Verifier 时没有强行捏造脚手架？
- [ ] RestClient 是否显式配置了超时？用的是否为 Boot 4.1 的 `spring.http.clients.connect-timeout` / `read-timeout`（旧名 `spring.http.client.*` 静默失效）？`onStatus` handler 内是否只 log 不抛？

### 日志（→ `logging.md`）
- [ ] 日志是否用 `@Slf4j`（Lombok），无手动 `Logger` 字段？
- [ ] 占位符格式（`{}`）是否正确，异常对象为最后参数？
- [ ] 密码、token、PII 是否脱敏后才记录？
- [ ] 日志级别是否选对（业务拒绝记 WARN 而非 ERROR；普通步骤不刷 INFO）？
- [ ] 按 ID 访问或修改受保护资源时是否校验了当前主体的归属/权限（水平越权）？

### 测试（→ `test-conventions.md` / `docs/guides/testing.md` / `docs/guides/contract-test.md`）
- [ ] 用户验收标准与外部可观察行为是否映射到具体测试，覆盖成功、适用的业务失败、边界和副作用？
- [ ] 是否区分行为覆盖缺口与测试风格偏好，不以固定测试数、行覆盖率或辅助类名称代替行为判断？
- [ ] 改前既有失败与本次引入失败是否有证据区分；实际执行结果与 `NOT RUN` 项是否如实记录？
- [ ] 测试类命名是否为 `*Test` / `*ApiTests` / `*ContractTest`，方法统一 `test{Action}{Entity}[{Condition}]`？
- [ ] API 测试是否使用 RestTestClient + RANDOM_PORT，且未引入 WebFlux/WebTestClient 或已移除的 @MockBean/@SpyBean？
- [ ] 项目采用 Contract Test 时，新增/变更端点是否同步消费者契约？
- [ ] 单元测试是否无 Spring Context（纯 Mockito）？
- [ ] 测试数据是否确定性，测试是否独立且不依赖执行顺序？@Sql 脚本是否幂等？
- [ ] 写路径是否做了三层断言（响应契约 + DB 状态 + 下游报文），失败场景是否断言无副作用？
- [ ] API 测试类是否标了 `@Transactional`？是否存在改断言、`@Disabled` 或放宽匹配来让测试变绿？
- [ ] WireMock stub 是否用 `equalToJson` 校验了请求体（`${json-unit.ignore}` 只用于动态字段）？边界探针是否覆盖空白串、`[{}]`、超长与基本类型 null？
- [ ] BaseApiTest、DatabaseVerifier、FixtureFileLoader 等是否仅在项目已有或确有复用价值时使用，而非为满足 checklist 强造？
