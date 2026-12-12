---
paths:
  - "**/src/test/**/*.java"
  - "**/src/test/**/*.groovy"
  - "**/src/test/**/*.sql"
---
# Test Conventions

> 编写或修改任何测试、新功能或端点前必须读 `docs/guides/testing.md`；Contract 测试同时读 `docs/guides/contract-test.md`。本文件定义测试层级选型、SB4 红线与防假绿断言契约。

## 1. 测试层级五选一决策表（在最轻量的正确层级验证，禁全堆 `@SpringBootTest`）
| 被测目标 | 最佳测试层级与工具 | 典型误区（禁止）|
|--------|---------|---------|
| **Entity 领域方法 / VO / 纯函数 Mapper** | **纯 JUnit 5 + AssertJ**（直接 `new` 对象，0 框架开销）| 为纯内存逻辑启动 Mockito 或 Spring Context |
| **Service / Handler / Checker 编排与分支** | **`@ExtendWith(MockitoExtension.class)`**（类名 `{Class}Test`）| **Mock 数据对象（Entity/VO/DTO/Command）**，或用 `@SpringBootTest` 跑单类分支 |
| **自定义 `@Query` / `@EntityGraph` / 持久化映射** | **`@DataJpaTest` + `@Import(Adapter/Repo)` + H2** | 用 Mockito mock Repository 自欺欺人（测不出 SQL 语法、字段映射与乐观锁错误）|
| **下游 Client 的请求构造 / 错误翻译** | **`@RestClientTest` + `MockRestServiceServer`**（或项目既有的 WireMock 模式） | 只 mock Client 而从不验证真实请求报文；或把 Client 细节塞进全量 API 测试 |
| **HTTP 协议 / 参数校验 / 异常映射 / 端到端链路** | **`@SpringBootTest(RANDOM_PORT)` + `@AutoConfigureRestTestClient`**（类名 `{Entity}ApiTests`） | 引入 WebFlux/`WebTestClient`，或用 MockMvc 代替真实 HTTP 序列化链路 |

- 测试方法命名全项目统一 **`test{Action}{Entity}[{Condition}]`**（如 `testCreateOrderWhenDuplicate`），示例与真实代码均禁止混用 snake_case。测试类名须匹配 Surefire 默认模式（`Test*` / `*Test` / `*Tests`），否则 CI 绿但没有执行。

## 2. Spring Boot 4 必知红线与 Context 缓存保护

- `@MockBean` / `@SpyBean` 与 `MockitoTestExecutionListener` **已在 SB4 移除**；集成测试替换 Bean 统一用 `@MockitoBean`/`@MockitoSpyBean`（**仅限测试类/基类字段或类级声明，严禁标在 `@Configuration` 类上**）；纯单测用 `MockitoExtension`，不要用 `@MockitoBean`。
- `@SpringBootTest` 不再自动配置测试客户端；Servlet MVC 项目统一用 `@AutoConfigureRestTestClient` 注入 `RestTestClient`，**严禁为此引入 `spring-boot-starter-webflux`**。
- **防止 Context 缓存击穿变慢**：
  - 禁止滥用 `@DirtiesContext`（数据重置一律用幂等 `@Sql`）；唯一允许的场景是测试修改了共享单例状态（如缓存管理器、JSON 配置）。
  - 多个测试类共用同一批 mock 时，用类级 `@MockitoBean(types = {A.class, B.class})` 或由它组成的复合注解统一声明；各类自行声明不同的字段级 `@MockitoBean` 会导致 Context 反复重建。
  - 同类集成测试共享相同的 `@MockitoBean` 集合与 `@ActiveProfiles("test")`，避免每个测试类重建独立 ApplicationContext。
- **API / 集成测试类禁止标 `@Transactional`**：测试事务里的数据对另一个线程的 HTTP 请求不可见，回滚还会掩盖约束冲突与提交阶段才暴露的问题；数据清理用 `@Sql`。

## 3. 反脆弱断言与代码锚点（消灭“假绿测试“）

- **独立与确定性**：测试间零顺序依赖；时间依赖通过 `@TestConfiguration` 注入 `Clock.fixed(...)`，禁止 `UUID.randomUUID()` 或未固定 `OffsetDateTime.now()` 导致偶发失败。
- **精准断言三原则**：① 业务异常必须同时断言 **`BusinessException.class` + 具体 `ErrorCode`**（禁止只断言 `RuntimeException` 或消息文本）；② 写操作 API 测试除校验 HTTP 响应外，必须验证 DB 状态或下游 WireMock 交互；③ **负向/失败场景（400/409）必须断言“无副作用“**（如 DB 记录未增加、`verify(0, postRequestedFor(...))` 证明未误触下游）。完整模板见 `docs/guides/testing.md` §5。
- **不得为了让测试变绿而改断言**：禁止删断言、放宽匹配、加 `@Disabled` 或改期望值迁就实现；只能修实现，或确认需求变更后再改契约。
- 不得用 `ReflectionTestUtils.setField` 等反射绕过领域方法构造状态；经公开行为或 `@Sql` 准备数据。

```java
// 1. 单测业务异常精确断言（必须锁住 ErrorCode，禁止只断言异常父类）
assertThatThrownBy(() -> service.findById(999L))
        .isInstanceOf(BusinessException.class)
        .extracting("errorCode").isEqualTo(ErrorCode.{ENTITY}_NOT_FOUND);

// 2. SB4 RestTestClient 真实 HTTP 断言（需要断言 4xx/5xx 时用 .exchange()，不用 exchangeSuccessfully()）
String body = restTestClient.post().uri("/api/v1/{resources}")
        .contentType(MediaType.APPLICATION_JSON).body(requestJson).exchange()
        .expectStatus().isCreated().expectBody(String.class).returnResult().getResponseBody();
```
