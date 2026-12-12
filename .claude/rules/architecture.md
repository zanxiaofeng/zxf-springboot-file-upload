---
paths:
  - "**/src/main/**/domain/**/*.java"
  - "**/src/main/**/application/**/*.java"
  - "**/src/main/**/infrastructure/**/*.java"
  - "**/src/main/**/rest/**/*.java"
---
# 分层架构规范（CQRS-lite）

> 唯一职责：定义 ApplicationService 门面、Command/Checker/Executor 与 Query 路径。通用规则以 shared core 为权威，不在此复制。

## Mandatory Guide Routing（动工前必读）

- IF 新增/修改功能、端点或任何 `src/test/**` 文件 -> MUST 读 `docs/guides/testing.md`。
- IF 新增/修改消费者契约或 Contract 测试 -> MUST 读 `docs/guides/contract-test.md`。
- IF 实现下游 HTTP/SFTP -> MUST 读 `docs/guides/downstream-conventions.md`。
- IF 全局异常、配置校验、日志基建、NullAway/Lombok/依赖或并发工具 -> MUST 读 `docs/guides/spring-boot-recipes.md`。
- IF Entity 模板、N+1 或 H2/MySQL 映射 -> MUST 读 `docs/guides/persistence-recipes.md`。
- IF 规划/执行 Flyway 迁移 -> MUST 读 `db-migration.md`（已含回填与破坏性变更模式）。
- IF 执行评审或判空治理 -> MUST 读 `docs/guides/code-review.md` 或 `docs/guides/null-check-governance.md`。

## 1. 分层与依赖

| 层 | 允许依赖 | 禁止依赖 |
|----|----------|----------|
| Domain | JDK、JPA、Spring Data 分页、Assert、已登记 Lombok；`infrastructure/domain`（仅 BusinessException/ErrorCode，供领域方法表达业务拒绝） | application、infrastructure 其他子包、rest |
| Application | domain；infrastructure 中下游 Client/SFTP 具体组件及登记的共享基建 | rest |
| Infrastructure | 自身子包及登记的底层共享类型 | application、rest、domain 业务模型 |
| rest | ApplicationService 与 Command/Query 签名、domain model（仅 Representation 转换）、infrastructure.rest/domain 基建 | Repository、Executor、Client 及其他技术包 |

- 全部具体类，不预抽 Port/Adapter 或 Service 接口；出现真实多实现再重新设计。
- Infrastructure 是最底层技术支撑层；`infrastructure/{layer}` 仅放跨层共享技术基建，且必须有真实行为或多模块复用，不建空标记基类或纯泛型壳，不放业务模型。
- Controller 不得绕过门面。

## 2. 包结构

```text
{base-package}/
├── domain/{entity}/
│   ├── model/{Entity}.java + {Entity}Status.java
│   ├── {Entity}Repository.java       # @Repository 具体类，内部使用包私有 JpaSupport
│   └── {Entity}Service.java          # 同聚合薄封装，无事务
├── application/
│   ├── ApplicationService.java       # 全项目唯一门面与事务边界
│   ├── command/{domain}/
│   │   ├── {Action}{Entity}Command.java
│   │   ├── checker/{Action}{Entity}CommandChecker.java   # 有规则才建
│   │   └── executor/{Action}{Entity}CommandExecutor.java
│   ├── query/{Action}{Entity}Query.java + executor/{Action}{Entity}QueryExecutor.java
│   └── event/                        # 提交后副作用监听器
├── infrastructure/
│   ├── application/PageableQuery.java
│   ├── domain/BusinessException.java + ErrorCode.java
│   ├── rest/ApiResponse.java + GlobalExceptionHandler.java
│   ├── downstream/{Service}Client.java
│   └── config/ + sftp/（按需）
└── rest/{domain}/
    ├── {Entity}Controller.java
    ├── representation/{Entity}Representation.java
    └── mapper/{Entity}RepresentationMapper.java
```

**异常口径唯一：** 所有业务错误只新增 ErrorCode 并抛 BusinessException；禁止 NotFoundException、ConflictException 或其他业务异常子类。

**具体类 Repository + 包私有 JpaSupport 骨架（禁止将 Repository 写成接口）：**

```java
interface {Entity}JpaSupport extends JpaRepository<{Entity}, Long> { } // 包私有实现细节

@Repository @RequiredArgsConstructor
public class {Entity}Repository {
    private final {Entity}JpaSupport jpa;
    public {Entity} save({Entity} entity) { return jpa.save(entity); }
    public Optional<{Entity}> findById(Long id) { return jpa.findById(id); }
}
```

## 3. 写链

```java
// 1. ApplicationService：全项目唯一门面，也是唯一事务边界；只做转发，不含业务判断
@Service
@RequiredArgsConstructor
public class ApplicationService {
    private final Create{Entity}CommandExecutor create{Entity}CommandExecutor;
    private final {Entity}ListQueryExecutor {domain}ListQueryExecutor;

    @Transactional
    public {Entity} {domain}Create(Create{Entity}Command command) {
        return create{Entity}CommandExecutor.execute(command);
    }

    @Transactional(readOnly = true)
    public Page<{Entity}> {domain}sAll({Entity}ListQuery query) {
        return {domain}ListQueryExecutor.execute(query);
    }
}

// 2. Executor：不加事务注解（边界在门面）；顺序固定为 check → 转换 → 持久化 → 发布事实
@Component
@RequiredArgsConstructor
public class Create{Entity}CommandExecutor {
    private final Create{Entity}CommandChecker checker;
    private final {Entity}Repository repository;
    private final ApplicationEventPublisher eventPublisher;

    public {Entity} execute(Create{Entity}Command command) {
        checker.check(command);                                 // 只读校验，只抛异常
        {Entity} entity = {Entity}.create(command.name());      // 转换（如密码哈希）在此
        {Entity} saved = repository.save(entity);
        eventPublisher.publishEvent(new {Entity}CreatedEvent(saved.getId(), saved.getName()));
        return saved;
    }
}
```

- Command 为扁平不可变 record，只携带原始输入；路径 id 通过显式复制绑定，不塞领域对象。格式校验注解标在 Command 上，由 Controller 的 `@Valid` 触发。
- Checker 只做唯一性、状态、乐观锁版本比对等聚合外语义校验，只读且绝不写库；无规则时省略 Checker。
- Executor 不互相调用、不加事务、不注入 Validator、不重复格式校验；仅以 id 为输入的删除等操作可不建 Command。
- Domain Service 仅薄封装同聚合 Repository，方法可命名 `byId` / `all` / `save` / `existsBy...`，无事务；不存在判断由用例抛 BusinessException。
- 副作用由 AFTER_COMMIT listener 调下游；事务内禁止直接 HTTP/SFTP。

## 4. 读链与门面

- 简单 Query 用 record；分页 Query 可继承 PageableQuery，由基类统一 clamp `page >= 0`、`1..100 size`。
- QueryExecutor 只读，返回 Domain/Page；RepresentationMapper 在 rest 层转响应，不把 Representation 泄入内层。
- 门面方法命名 `{domain}{Action}`：`userCreate`、`userById`、`usersAll`、`orderDeleteById`；项目内保持统一。Controller 只注入 ApplicationService 与本域 RepresentationMapper。

## 5. rest、持久化与测试

- Controller 零业务逻辑、零 try-catch；Command 可直接作为 `@RequestBody`；响应写法见 `api-conventions.md` §2。
- Entity、@Version、STRING 枚举、稳定 equals/hashCode 和约束三层对齐完全遵循 `db-conventions.md`。
- Domain/Checker/Executor 使用纯 Mockito；持久化用 @DataJpaTest；API 用 RANDOM_PORT + RestTestClient + H2。
- 新增用例（先写该层失败测试再实现）：门面事务、Checker 只读、Executor 不互调、Controller 未绕过、事务内无下游、错误码与测试已同步。
