---
paths:
  - "**/*.java"
---
# Java 编码与设计选型规范

> 本文件聚焦**多方案选型与高频坏味道防御**，不复述基础语法。校验、异常、日志分别以 `validation.md`、`exception-handling.md`、`logging.md` 为权威；NullAway、依赖与并发配置见 `docs/guides/spring-boot-recipes.md`。

## 1. 基础铁律与可读性边界

- **依赖注入**：生产代码唯一使用构造器注入（`@RequiredArgsConstructor`），禁止字段 `@Autowired`、禁止 `new` 业务协作者、Spring Bean 禁用 `@UtilityClass`。
- **命名与分支**：禁止自造缩写（`usr`/`cfg`/`amt`）；**优先卫语句（Guard Clauses）提前返回，分支嵌套不得超过 2 层**；简单对称的二元逻辑允许 `if-else`，禁止为消灭关键字强造查表或晦涩三元表达式。
- **Javadoc 聚焦契约**：公开契约接口（Port / UseCase / Facade）与复杂领域规则强制编写 Javadoc（说明业务意图、前置条件与边界）；简单 CRUD、record 访问器不写复述签名的冗余注释。

## 2. 多方案选型对照表（拒绝劣等写法，统一最佳方案）

| 场景 | 最佳选型（采用） | 劣化写法（禁止） |
|-------------|------------------|----------------------|
| **DTO / 命令 / 查询载体** | 一律 `record`。**值对象（VO）判据**：出现格式校验、业务运算或多字段组合，即建不可变 `record` 值对象（紧凑构造器自校验，样例见 `docs/guides/persistence-recipes.md` §1） | 用可变 POJO + `@Data` 当 DTO；金额、标识符到处用裸 `Long` / `String`；在多个类重复散落相同格式/区间校验 |
| **Optional 与延迟求值** | 仅作返回值；集合无值直接返回空集合（`List.of()`），不返回 `null`；默认值涉及方法调用或新建对象时**必须用 `orElseGet(() -> ...)`**，单值必须存在用 `orElseThrow(...)`。**例外**：Controller 的 `@RequestParam` / `@RequestHeader Optional<T>` 是 Spring MVC 原生解包，允许 | 用作字段或普通形参、`Optional<Collection<T>>`、裸 `get()`，或用急切求值的 `orElse(expensiveCall())` |
| **判空与默认值工具** | 字符串用 Spring `StringUtils.hasText`；集合/Map 用 `CollectionUtils.isEmpty`；非空回退用 `Objects.requireNonNullElseGet`  | 手写 `s == null \|\| s.trim().isEmpty()`、`list == null \|\| list.size() == 0` 或混用多套 StringUtils |
| **集合创建与首尾访问** | 不可变字面量用 `List.of()`；入参防御复制用 `List.copyOf()`（两者遇 `null` 元素抛 NPE，含 `null` 的外部数据先过滤）；首尾元素用 Java 21 `getFirst()` / `getLast()`；数值裁剪用 `Math.clamp()`  | 误把 `Collections.unmodifiableList`（仅视图）当不可变拷贝；手写 `list.get(list.size() - 1)` |
| **Stream 复杂度控制** | 终端用 `.toList()`；`Collectors.toMap` 必须提供 merge 函数（重复 key 会在运行期抛 `IllegalStateException`）；**嵌套或复杂转换 > 2 层时必须拆具名方法或改回命令式循环**  | 超过 2 层嵌套 `flatMap/collect` 的不可调试长链、不给 merge 函数的 `toMap`、非调试用 `peek()`、字段存 `Stream`、盲用 `parallelStream()` |
| **时间与 JSON 库** | 统一 `OffsetDateTime`（UTC 存储）+ 注入 `Clock`；纯日期用 `LocalDate`、机器时间戳用 `Instant`；SB4 Jackson 3 核心类从 `tools.jackson` 导入（注解仍用 `com.fasterxml.jackson.annotation`） |  使用 `Date` / `Calendar` / `LocalDateTime`；混用 Jackson 2 `com.fasterxml.jackson.databind` |
| **静态工具类与告警抑制** | 仅 Lombok `@UtilityClass` 生成成员禁 `static import`，AssertJ/Mockito 正常 `static import`；`@SuppressWarnings("unchecked")` 仅限人工验证后的最小范围并注释原因 | 全项目一刀切禁止 AssertJ/Mockito `static import`；用 `@SuppressWarnings` 压掉类型不安全告警 |

## 3. OO 职责唯一归属（防止贫血模型与上帝类）

| 业务逻辑类型 | 唯一正确归属 | 典型反模式（禁止）|
|------------|----------------|---------------|
| **单 Entity 自身状态变更与不变式** | **Entity 领域方法**（如 `order.cancel()`、`user.rename(newName)`） | **Feature Envy**：在 Service 中 `if (order.getStatus() == ...) order.setStatus(...)` 替实体做判断和修改 |
| **聚合内集合** | **领域方法**（`order.addItem(item)`）维护集合与不变式，不对外暴露可变集合引用（`@OneToMany` 同样适用） | 外部 `order.getItems().add(item)` 绕过聚合不变式 |
| **跨聚合规则 / 需查库或调下游的校验** | **用例层（Service / Handler / Checker）或 Domain Service** | 在 Entity 内部注入 Bean，或在 Mapper / `ConstraintValidator` 中查库 |
| **跨对象协作** | 向直接协作者请求意图方法（`order.shippingCity()`），不逐级取内部结构 | 跨领域对象 getter 链（`order.getCustomer().getAddress().getCity()`）；Fluent DSL 与 DTO record 组件访问除外 |
| **状态 / 事件类型多分支** | 首次出现用 `if` / `switch`；**同类分支第二次出现**才引入 **`sealed` 接口 + `switch` 穷尽匹配**（不写多余 `default`，保留编译器新增分支告警） | 为想象的变化预抽接口、策略类（YAGNI）；多处散落 `if-else` / `instanceof` 链，新增类型时漏改分支 |
| **可扩展外部业务策略路由** | 策略接口 + **`Map<Type, StrategyBean>` 构造器注入查表** | 在单个 Service 方法内堆砌不断膨胀的 `switch/if-else` 违反开闭原则（OCP） |
| **接口能力** | 按能力拆分接口；未实现的能力不写进接口 | `UnsupportedOperationException` 充当未实现存根；大而全接口强迫空实现（ISP） |
| **DTO ↔ Entity 转换** | 无状态 `@Component` **Mapper**，手动映射（不用 MapStruct），纯函数、不查询 Repository、不夹带业务校验；分页转换用 `page.map(mapper::toResponse)` | 在 Mapper 内调用 Repository 补数据、映射中加带业务状态校验、手写 `new PageImpl(...)` |

## 4. Null 安全、Lombok 与安全红线

- **Null 契约三层防御**：① 包/类级 JSpecify `@NullMarked` + 可空处 `@Nullable`（禁 `javax.annotation` 与 Spring 7 已废弃的 `org.springframework.lang.Nullable`——Actuator endpoint 等框架集成点已不再识别它）；② 外部输入用 Bean Validation（`@RequestParam(defaultValue = "...")` 对空串 `""` 同样生效）；③ 内部非 Spring 对象用 `Objects.requireNonNull` / Spring `Assert`。
- **Lombok 禁区**：JPA Entity 禁用 `@Data`（用 `@Getter` + `db-conventions.md` 稳定 `equals/hashCode`）；敏感字段必加 `@ToString.Exclude`；Lombok `@NonNull` 只用于构造器必填依赖，**禁止用于 DTO/入参校验**（抛 NPE 进 500 兜底，进不了 400 校验通道）。
- **安全与边界底线**：Controller 不穿透调 Repository/Client；异常转换必保留 `cause`；SQL 必参数化，禁反序列化不可信数据，密码/token/PII 绝不进日志、异常消息或 `toString()`；按 ID 访问或修改受保护资源必须校验当前主体的归属/权限，不依赖“客户端猜不到 ID”；类 >200 行、注入依赖 >5 个或公开方法 >10 个时审视职责拆分。
