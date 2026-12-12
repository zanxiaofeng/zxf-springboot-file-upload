---
paths:
  - "**/src/main/**/*.sql"
  - "**/src/main/**/*Repository.java"
  - "**/src/main/**/*JpaAdapter.java"
  - "**/src/main/**/domain/**/*.java"
  - "**/src/main/**/*JpaSupport.java"
---
# Database Conventions

> 本文件保留 Entity 与 DDL 高频约束；完整 Entity / VO 模板、H2/MySQL 映射、ID 策略、MyBatis 对照与 N+1 样例见 `docs/guides/persistence-recipes.md`，迁移规则见 `db-migration.md`。

## 1. Entity 红线

| 规则 | 约定 |
|------|------|
| 可变实体 | 必须有 `@Version`，DDL 对应 `version BIGINT NOT NULL` |
| 时间戳 | `OffsetDateTime` + `@PrePersist` / `@PreUpdate`；不要只用 `@Builder.Default` 初始化审计时间 |
| 枚举 | `@Enumerated(EnumType.STRING)`，禁止 ORDINAL |
| 必填字段 | Entity `nullable=false`、DTO 约束、DDL NOT NULL 三层一致；长度和唯一约束同样对齐 |
| 构造器 | JPA protected 无参构造器；业务创建经工厂/Builder，不暴露通用 public setter |
| 状态迁移 | 使用意图明确的领域方法，不在 Mapper/Controller 逐字段修改状态 |
| Lombok | Entity 禁止 `@Data`；toString 排除懒加载关联与敏感字段 |
| 软删除 | 按需使用 Hibernate 7 `@SQLRestriction`，不使用已废弃 `@Where` |

```java
// equals 仅在双方 id 均非空且相等时成立；equals 用 instanceof，hashCode 固定为类字面量——
// 持久化前后稳定，且与可 equals 的子类/Hibernate 代理保持相同哈希。禁止 Objects.hashCode(id)。
@Override
public boolean equals(Object other) {
    if (this == other) { return true; }
    if (!(other instanceof {Entity} that)) { return false; }
    return id != null && id.equals(that.id);
}

@Override
public int hashCode() {
    return {Entity}.class.hashCode();
}
```

## 2. 关联映射与 N+1 查询选型决策（高频性能陷阱防御）

- **关联关系最小化**：**跨聚合一律只存外键 ID（`Long customerId`），禁止跨聚合建 JPA 对象引用**；仅聚合根与强一致共同变更的子实体可建单向或受控 `@OneToMany`。
- **消灭隐式 EAGER**：JPA 的 `@ManyToOne` 与 `@OneToOne` **默认是 `EAGER`**——代码中所有关联注解**必须显式声明 `fetch = FetchType.LAZY`**。注意 `@OneToOne` 在不持外键的 `mappedBy` 一侧 LAZY 不生效（未做字节码增强时仍会立即加载），这类关系优先改为只存外键 ID。
- **N+1 防护方案三选一（严禁无脑 `JOIN FETCH`）**：
  1. **单对象或无分页小结果集需连带子集合** → 用 `@EntityGraph(attributePaths = {...})` 或 `@Query("... JOIN FETCH ...")`。
  2. **带 `Pageable` 分页的查询需加载 `@OneToMany` 集合** → **严禁在分页查询上直接 `JOIN FETCH` 一对多集合**（会导致 Hibernate 退化为全表加载内存分页 `HHH90003004` 引发 OOM！），必须改用 **`@BatchSize(size = 50)`** 或“先分页查主表 ID 列表 → 再 `WHERE id IN (:ids)` 批量装配”。Hibernate 默认对这种写法只打一行 WARN，必须开启 `hibernate.query.fail_on_pagination_over_collection_fetch` 让它直接失败（配置见 `tech-stack.md`）。
  3. **只读列表 / 多表汇总展示** → 直接定义 **`record` / 接口 Projection 投影查询**，只查所需列，不加载完整受管 Entity（省去脏检查与关联查询开销）。
- **索引设计**：外键列、唯一约束、高频 `WHERE` 与 `ORDER BY` 列必须建索引；复合索引遵循**高选择性列在前 + 最左前缀匹配**；命名统一 `idx_{table}_{column}` / `uk_{table}_{column}` / `fk_{table}_{referenced}`。

## 3. DDL 与兼容性

- 所有 DDL 经 Flyway；迁移规则（已合入永不修改、H2/MySQL 可移植、破坏性变更流程）以 `db-migration.md` 为唯一权威。
- Spring Boot 4 数据层易错点：`@EntityScan` 使用 `org.springframework.boot.persistence.autoconfigure.EntityScan`；异常翻译属性为 `spring.persistence.exceptiontranslation.enabled`（Boot 3 的 `spring.dao.exceptiontranslation.enabled` 已改名，写旧名静默失效）；注解处理器使用 `hibernate-processor`。
- 约束最终兜底异常由全局 Handler 映射通用 409，实体语义错误应在用例层前置检查，不能把 DataIntegrityViolation 硬编码成某一实体错误。
