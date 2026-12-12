# 测试与 TDD 指南

> 新功能/端点与任何测试改动的唯一流程和编码指南。Contract 细节见 `docs/guides/contract-test.md`，下游集成见 `docs/guides/downstream-conventions.md`。

**统一前提（全文适用，不再逐节重复）：** 测试数据、文档、辅助类和目录结构一律**沿用目标项目现状**。下文出现的基类、Verifier、Fixture、Mock 工厂等类名都是“模式”而非要求：项目已有就复用，没有就用标准 API 直接写。**不得为了匹配示例强造脚手架，也不得为满足清单机械凑用例**；覆盖以验收标准与业务意义为准。

## 1. 新功能 / 端点 TDD Workflow

> 新功能 / 新端点实现时先执行本流程；评审清单见 `docs/guides/code-review.md`。

### 1.1. Step-by-Step

1. **Requirement Analysis**：从用户请求、既有需求文档和验收标准提取业务规则、边界与失败语义；只澄清真正影响实现的缺口，不以固定路径阻断探查。
2. **Establish a Baseline**：运行与目标范围相关的既有测试，确认改前行为；既有失败与本次改动的责任边界必须分清。
3. **Write Failing Tests (Red)**：在最适合证明行为的层级先写失败测试（层级选型见 `test-conventions.md` §1）。端点从 API 测试证明外部契约，领域规则用单元测试。
4. **Minimal Implementation (Green)**：按 `architecture.md` 的依赖方向实现使测试通过的最小改动；不为单次实现强抽接口，也不绕过项目既有端口。**同一错误连续 3 次修复无效就停**：不要再试第四次，先输出已试过的修法、完整错误栈与怀疑点，再决定下一步。
5. **Refactor**：保持测试绿灯，按 `docs/guides/code-review.md` 检查重复、命名和分层；不得用整文件回滚丢弃同文件中不属于本次任务的修改。
6. **Contract Verification**：项目已采用 Spring Cloud Contract 或其他消费者契约时，为新增/变更的已发布端点同步契约。覆盖成功及有业务意义的错误语义；不以契约测试替代 API 测试。
7. **Documentation Update**：只更新项目实际维护且受影响的 API 规格、领域模型、需求状态和 ADR；下游副作用、错误语义或不兼容变化必须同步。

### 1.2. Downstream Integration Order

1. 按 `architecture.md` 与 `docs/guides/downstream-conventions.md` 确定调用方依赖的端口或具体 Client，不重复创建既有抽象。
2. 在 API 测试中建立下游 stub 与交互验证，先覆盖成功、失败、超时等对主链路有影响的行为。
3. 在 Green 阶段实现 Client、配置与属性绑定；超时、重试和错误翻译遵循 `docs/guides/downstream-conventions.md`，不自行发明第二套默认值。
4. 保持事务边界清晰：下游调用不得无意纳入数据库事务；需要提交后执行时使用项目既有事件/补偿机制。

### 1.3. New Endpoint Checklist

- [ ] URL、HTTP Method、成功码和错误码符合 `api-conventions.md`；响应包装沿用项目统一类型。
- [ ] 请求校验、路径参数约束和异常翻译符合 `validation.md` 与 `exception-handling.md`。
- [ ] API 测试覆盖成功路径及有业务意义的校验失败、资源不存在、状态冲突等适用场景。
- [ ] 写操作验证外部可观察结果：DB 状态或下游副作用。
- [ ] **边界探针**（按声明了哪些约束选取，防“约束被静默跳过、测试照样绿”）：空白串 `" "` → 400 且 `errors[].field` 正确；嵌套 DTO 传 `null` 与非法值 → 级联生效；`items: []` 与 `items: [{}]` → 分别命中容器约束与元素约束；超长字段 → 400 而非落库或 500；基本类型字段显式 `null` → 反序列化层 400。
- [ ] 项目采用契约测试时同步消费者契约；未采用时不新增一套仅用于满足清单的框架。
- [ ] API 规格记录真实请求/响应、错误语义和下游副作用。

### 1.4. Done Criteria

- 所有用户验收标准都有对应实现和可核验测试。
- 相关 API、单元、集成与契约测试按项目实际适用项通过。
- 受影响文档已同步。
- 按目标项目记载的完整验证命令复验；不能执行的项目明确列为未验证。

## 2. 测试分层

| Layer | 建议包 | Scope | 标准工具 | Naming |
|-------|--------|-------|----------|--------|
| Unit | `unit/` | 单类/领域规则，协作者 mock | JUnit 5 + Mockito + AssertJ，无 Spring | `{ClassUnderTest}Test` |
| API / Integration | `integration/` | 完整 HTTP → 用例 → 持久化链 | RANDOM_PORT + RestTestClient + H2；下游 WireMock | `{Entity}ApiTests` |
| Persistence Slice | `support/` 或项目既有位置 | JPA Adapter/Repository | `@DataJpaTest` + H2 | `{ClassUnderTest}Test` |
| Contract | `contract/` | 已采用消费者契约的公开接口 | 项目现有 Contract 工具链 | `{ClassUnderTest}ContractTest` |

- 测试方法统一 `test{Action}{Entity}[{Condition}]`，包括示例与错误场景。
- 单测失败定位单类，API 测试证明外部行为，持久化切片证明映射/查询；不要把所有测试堆到 @SpringBootTest。

## 3. 单元测试

```java
@ExtendWith(MockitoExtension.class)
class {Entity}ServiceTest {
    @Mock private {Entity}Repository repository;
    @InjectMocks private {Entity}Service service;

    @Test
    void testFind{Entity}ById() {
        {Entity} entity = {Entity}.builder().id(1L).build();
        given(repository.findById(1L)).willReturn(Optional.of(entity));

        {Entity}Response actual = service.findById(1L);

        assertThat(actual.id()).isEqualTo(1L);
    }

    @Test
    void testFind{Entity}ByIdWhenNotFound() {
        given(repository.findById(999L)).willReturn(Optional.empty());

        assertThatThrownBy(() -> service.findById(999L))
                .isInstanceOf(BusinessException.class)
                .extracting("errorCode").isEqualTo(ErrorCode.{ENTITY}_NOT_FOUND);
    }
}
```

- 纯函数/Mapper 直接 new，不起 Spring；只 mock 直接协作者，不 mock 值对象。
- AssertJ/Mockito static import 正常使用；仅 Lombok @UtilityClass 生成成员需要显式类名调用。

## 4. Spring Test Context（Boot 4 易错点）

- `@MockBean` / `@SpyBean` 的替代、`@MockitoBean` 的声明位置与 Context 缓存保护见 `test-conventions.md` §2。
- `@SpringBootTest` 不再自动配置 MockMvc 和所有测试客户端；API 测试统一 `@AutoConfigureRestTestClient` + `org.springframework.test.web.servlet.client.RestTestClient`。
- `spring-boot-starter-webmvc-test` 在 Boot 4.1 已传递所需 RestTestClient 模块；不要为测试引入 `spring-boot-starter-webflux`，也不要误加面向 @RestClientTest 的 restclient-test starter。
- 测试专用 Bean 用 `@TestConfiguration` + `@Import` 提供，不为测试修改生产可见性。

```java
// 生产：Clock 作为 Bean 注入，业务代码不直接 OffsetDateTime.now()
@Bean
public Clock clock() { return Clock.systemDefaultZone(); }

// 测试：固定时间必须标 @Primary，否则两个 Clock Bean 导致 NoUniqueBeanDefinitionException
@TestConfiguration
static class FixedClockConfig {
    @Bean
    @Primary
    Clock fixedClock() { return Clock.fixed(Instant.parse("2026-01-01T00:00:00Z"), ZoneOffset.UTC); }
}
```

## 5. API 测试：三层断言模板

写路径与失败场景各一个模板。响应契约、DB 状态、下游交互三层缺一不可；只断言“201 / 非 null / contains(name)”是假绿测试。

```java
// 写路径：响应契约 + DB 状态 + 下游报文
@Test
@Sql(scripts = {"classpath:sql-data/cleanup/cleanup-all.sql", "classpath:sql-data/init/data.sql"},
        executionPhase = Sql.ExecutionPhase.BEFORE_TEST_METHOD)
void testCreate{Entity}() {
    int before = jdbcTemplate.queryForObject("select count(*) from {table}", Integer.class);
    {Service}Stubs.mockAccepted();                                    // WireMock stub，写法见 downstream-conventions §9

    restTestClient.post().uri("/api/v1/{resources}")
            .contentType(MediaType.APPLICATION_JSON).body(requestJson)
            .exchange()
            .expectStatus().isCreated()
            .expectHeader().contentType(MediaType.APPLICATION_JSON)
            .expectBody().jsonPath("$.code").isEqualTo("{success-code}")     // 响应契约：锁住契约字段，比较模式见 §7
            .jsonPath("$.data.name").isEqualTo("example")
            .jsonPath("$.data.id").isNotEmpty();                             // 动态字段只断言存在

    assertThat(jdbcTemplate.queryForObject("select count(*) from {table}", Integer.class))
            .isEqualTo(before + 1);                                        // DB：确实落库
    verify(postRequestedFor(urlEqualTo("/api/v1/{downstream-path}"))
            .withRequestBody(equalToJson(expectedDownstreamJson)));        // 下游：报文正确
}

// 失败场景：错误契约 + 无副作用
@Test
void testCreate{Entity}WhenNameBlank() {
    int before = jdbcTemplate.queryForObject("select count(*) from {table}", Integer.class);

    restTestClient.post().uri("/api/v1/{resources}")
            .contentType(MediaType.APPLICATION_JSON).body("{\"name\":\" \"}")
            .exchange()
            .expectStatus().isBadRequest()
            .expectBody().jsonPath("$.code").isEqualTo("000002")     // 以项目 ErrorCode 为准
            .jsonPath("$.errors[0].field").isEqualTo("name");

    assertThat(jdbcTemplate.queryForObject("select count(*) from {table}", Integer.class)).isEqualTo(before);  // DB 无变化
    verify(0, postRequestedFor(urlEqualTo("/api/v1/{downstream-path}")));                                          // 下游未被触发
}
```

```java
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@AutoConfigureRestTestClient
@ActiveProfiles("test")
class {Entity}ApiTests {
    @Autowired
    private RestTestClient restTestClient;
    @Autowired
    private JdbcTemplate jdbcTemplate;
}
```

- **API 测试类禁止标 `@Transactional`**：测试事务里的数据对另一个线程的 HTTP 请求不可见，回滚还会掩盖唯一约束冲突和提交阶段才暴露的问题；数据清理用 `@Sql`。
- RANDOM_PORT 下 Boot 自动绑定实际随机端口和 context path；不再手写 localhost + @LocalServerPort。
- 请求体使用 `.body(...)`；需要断言 4xx/5xx 时使用 `.exchange()`，不要用只接受 2xx 的 `exchangeSuccessfully()`。
- 可用 `expectBody(String.class).returnResult()` 获取 `EntityExchangeResult` 后交给项目既有 JSON 断言工具，也可用 `expectBody().jsonPath(...)` 链直接断言字段。
- Spring Test 字段注入仅限测试类；生产代码仍必须构造器注入。

## 6. 数据与独立性

1. 禁止执行顺序依赖、共享可变状态、随机数据和未固定 Clock。
2. **前置数据用 `@Sql` 预置**，不在测试里链式调用 POST 接口运行时造数据（用例耦合、顺序依赖、慢）。
3. 使用 `@Sql` 时遵循三层幂等约定：cleanup 用 `DELETE FROM` 按外键反序清理（**禁止 `TRUNCATE`**，H2 外键下会报错）；`init/data.sql` 全局种子数据固定 ID `1~99` 与显式时区时间；`cases/*.sql` 用例专属数据使用 ID `>= 100` 防止主键冲突。**执行顺序**是类级（基类）`@Sql` → 方法级 `@Sql` → 测试体，用例专属数据不要写进全局 init。
4. H2 的 CLOB 列在 `@Sql` 里用 `UTF8TOSTRING(FILE_READ('classpath:sql-data/cases/{name}.txt'))` 读取长文本，不直接内联长字符串。

```java
@Test
@Sql(scripts = {"classpath:sql-data/cleanup/cleanup-all.sql",
        "classpath:sql-data/init/data.sql",
        "classpath:sql-data/cases/order-pending.sql"},
        executionPhase = Sql.ExecutionPhase.BEFORE_TEST_METHOD)
void testGet{Entity}ById() { ... }
```

- H2 + Flyway 执行真实迁移，不连接真实 MySQL；`application-test.yml` 标准兼容配置（动态 WireMock 端口 `0`）：

```yaml
spring:
  datasource:
    url: jdbc:h2:mem:testdb;MODE=MySQL;DB_CLOSE_DELAY=-1;DATABASE_TO_LOWER=TRUE;CASE_INSENSITIVE_IDENTIFIERS=TRUE
  jpa.hibernate.ddl-auto: none
wiremock.server.port: 0
```

## 7. 断言与副作用

| 层级 | 何时必须 | 标准做法 |
|------|----------|----------|
| HTTP / 返回值 | 每个 API/用例行为测试 | 状态、关键契约字段、错误码/字段；不只断言非 null |
| Database | 创建/更新/删除需要证明持久化时 | JdbcTemplate/Repository 直接查询；项目已有 DatabaseVerifier 则沿用 |
| Downstream | 用例应触发/不触发下游时 | WireMock 请求匹配与调用次数；已有 MockFactory/Verifier 则沿用 |
| File/SFTP | 用例有文件副作用时 | 读回文件内容比对、断言不存在、断言目录内数量 |

**JSON 比较模式选型：**

| 断言对象 | 采用 | 劣化写法（禁止） |
|----------|------|------------------|
| 成功响应 | 明确写出契约字段（`code`、`data` 关键字段、分页元数据）；仅动态字段（id、时间戳、traceId）用匹配器或占位符 | 只断言 `contains("name")`、非 null；或整份响应全部通配 |
| 错误响应 | 严格比较：`code` 固定，`message` / `errors[]` 结构固定，不含模板变量 | 宽松比较会漏掉敏感字段泄漏与新增字段造成的契约变化 |
| 敏感字段 | 显式断言 `password`、`token` 等不出现在响应体 | 只断言“期望的字段在”，不看多出来的字段 |

- Given/When/Then 可读即可，不机械要求注释或固定三段辅助方法。
- 响应断言可使用项目 JsonAssert/json-unit；没有时使用 Boot 已提供的 JSON 断言或 AssertJ。
- 下游失败、超时和重试只在影响主链路行为时建立对应 stub 与断言。
- WireMock stub 与 verify 的写法见 `docs/guides/downstream-conventions.md` §9。

## 8. 持久化切片

端口式架构测试 JpaAdapter，具体类架构测试 Repository；只加载必要组件：

```java
@DataJpaTest
@Import({Entity}JpaAdapter.class)
class {Entity}JpaAdapterTest {
    @Autowired
    private {Entity}Repository repository;

    @Test
    void testSaveAndFind{Entity}() {
        {Entity} saved = repository.save({Entity}.builder().name("test").build());

        Optional<{Entity}> found = repository.findById(saved.getId());

        assertThat(found).isPresent();
    }
}
```

重点验证真实映射、约束、版本、关联加载与迁移兼容性，而不是重复 Spring Data 框架自身测试。

## 9. 完成检查

- [ ] 测试类/方法命名符合分层与 `test{Action}{Entity}[{Condition}]`。
- [ ] 单测无 Spring；API 测试 RestTestClient + RANDOM_PORT + H2，无 WebFlux/WebTestClient，无类级 `@Transactional`。
- [ ] Boot 4 使用 @MockitoBean，不再出现 @MockBean/@SpyBean。
- [ ] 成功、业务失败、边界（含 §1.3 探针）和副作用按验收标准覆盖。
- [ ] 每个测试独立、数据确定、@Sql 幂等，不依赖执行顺序。
- [ ] 未触发的下游也验证了关键负向场景（调用 0 次）。
- [ ] 没有通过改断言、`@Disabled` 或放宽匹配来让测试变绿。
- [ ] 实际运行相关测试并记录结果；未执行项明确标 NOT RUN。
