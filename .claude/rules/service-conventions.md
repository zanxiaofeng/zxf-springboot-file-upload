---
paths:
  - "**/src/main/**/*Service.java"
  - "**/src/main/**/*Handler.java"
  - "**/src/main/**/*Executor.java"
  - "**/src/main/**/*FacadeImpl.java"
  - "**/src/main/**/application/**/event/**/*.java"
---
# 用例 / Service 层通用规范

> 组件形态、业务规则归属与命名由 `architecture.md` 决定；本文件只定义事务、事件、更新语义、批量操作和并发的通用约束。

## 1. 用例与事务

- 用例入口负责编排与需外部状态的语义校验；被编排的 Executor / Checker / Repository / Mapper 不另开事务。
- 一个公开用例方法对应一个清晰事务边界。类级 `@Transactional(readOnly = true)` + 写方法覆盖，或每个方法显式标注；项目内统一一种风格，cqrs-lite 按 architecture 在门面方法标注。
- 传播默认 REQUIRED；`REQUIRES_NEW` 只用于确需独立提交的场景（如审计日志必须落库、不随主事务回滚）；NESTED 不是独立物理事务，采用前须验证数据库语义。回滚规则与 rollback-only 陷阱见 `exception-handling.md` §4。
- 同类内部调用绕过 Spring AOP 代理；优先拆分协作者，不用自注入掩盖职责混乱。
- **禁止事务内直接调用耗时下游 HTTP/SFTP**；写用例确需下游结果时，先在事务外调用，再开短事务落库并注明一致性窗口；readOnly 是优化和意图，不是数据库安全边界。

## 2. 副作用与事件

- 事务内只持久化状态并发布普通 POJO/record 事实（不继承 Spring `ApplicationEvent`）；副作用由应用层监听器处理。

| 监听方式 | 语义 | 适用 |
|---------|------|------|
| 同步 `@EventListener` | 发布调用栈内执行，失败向上传播、回滚同事务 | 必须与业务同事务完成的处理 |
| `@TransactionalEventListener(phase = BEFORE_COMMIT)` | 提交前执行，失败阻止提交 | 同事务的补充校验 / 持久化 |
| `@TransactionalEventListener(phase = AFTER_COMMIT)` | 提交后执行，失败不回滚业务 | 通知、唤醒等下游副作用（默认选它） |

- `AFTER_COMMIT` 无活动事务时默认不执行（`fallbackExecution = true` 虽可执行但失去提交相位保证，慎用）。
- 叠加 `@Async` 后监听器不继承原线程事务，监听内写库需 `REQUIRES_NEW` 独立事务，且存在“业务已提交、监听器未执行即宕机”的丢失窗口；要求跨重启不丢失或跨服务至少一次时，采用 Outbox 等持久化机制。
- 监听器只处理副作用，不复制用例业务规则；下游实现与失败分类见 `docs/guides/downstream-conventions.md`。

```java
// 用例方法（事务内）：只持久化并发布 record 事实
eventPublisher.publishEvent(new {Entity}CreatedEvent(saved.getId(), saved.getName()));

// 监听器（事务提交后执行）：调用下游 Client
@TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
public void onCreated({Entity}CreatedEvent event) { client.sendNotification(event); }

// 多种事件：sealed 接口 + 穷尽 switch，不写 default
public sealed interface {Entity}Event permits {Entity}Created, {Entity}Cancelled { }
```

## 3. DTO、更新语义与批量操作

- **Mapper 边界**：无状态 `@Component` 手动映射，不查询 Repository、不夹带业务校验（用例层先取齐数据再交给它）；选型见 `java-coding-standard.md` §3。
- **Update 的 `null` = 不更新，不是清空**；需要清空时用显式标志字段或独立端点。**必须先 `repository.findById(id).orElseThrow(...)` 加载受管实体，再逐字段判空调用实体领域方法**；**严禁 `new` 一个新 Entity 把请求字段拷进去直接 `save()`**（会导致未传字段、`createdAt` 及 `@Version` 被覆盖或丢失！）。

```java
@Transactional
public {Entity}Response update(Long id, Update{Entity}Request request) {
    {Entity} entity = repository.findById(id)
            .orElseThrow(() -> new BusinessException(ErrorCode.{ENTITY}_NOT_FOUND, id));
    if (request.name() != null) { entity.rename(request.name()); }
    return mapper.toResponse(entity);
}
```

- **批量操作防应用层 N+1**：处理集合输入时，**严禁在 `for` / `stream` 循环内逐条调用 `repository.findById()` 或下游接口**；必须先用 `findAllById` / `WHERE x IN (:list)` 一次查出并转为 `Map<ID, Entity>` 内存关联，写操作优先批量 `saveAll`。
- **缩小写事务锁粒度**：若写用例包含“复杂计算 / 文件流解析 / 只读远程预检“，应在开启数据库写操作前完成准备，避免长事务占用数据库连接池。

## 4. 并发与查询

- 请求携带 version 时可在用例入口提前比对，最终冲突仍由全局 Handler 统一映射 409。
- JPA flush 可能发生在代理提交阶段，禁止在用例方法内 try-catch 乐观锁异常假装能可靠处理。
- 重试（如 `@Retryable`）仅用于明确可重试的失败，且**必须确保 Retry advice 先于 Transaction advice 执行**（否则在已标记 rollback 的同一旧事务内重试必败）；不对业务拒绝或不确定已执行的副作用盲目重试。
- 集合查询返回空集合，不返回 null；用例循环互调、为未来多实现预抽接口（架构 Port/Facade 除外）同样禁止。

## 5. 并发写选型（防“读-改-写”竞态）

| 并发场景 | 最佳选型（采用） | 劣化写法（禁止） |
|---------|------------------|------------------|
| 唯一性（用户名、订单号） | 用例层前置查重给出友好错误 + **DDL 唯一约束兜底**，`DataIntegrityViolationException` 由全局 Handler 映射 409 | 只查不建唯一约束（并发下重复落库）；只靠约束不给前置检查 |
| 扣减 / 余额 / 库存 | **条件 UPDATE**：`update … set stock = stock - :n where id = :id and stock >= :n`，按影响行数判定成败 | 读-改-写（`getStock()` → 计算 → `setStock()`）；依赖 `synchronized` 或盲目重试 |
| 重复提交（POST 重试、消息重投） | 幂等键 + 去重记录（唯一约束），重复请求返回首次结果 | 只靠前端防抖，服务端不做幂等 |
