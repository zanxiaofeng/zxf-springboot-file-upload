# Downstream Integration Conventions

> **按需查阅：** 编写 / 修改下游 Client、弹性配置或下游 Mock 时阅读。事务边界与 Domain Event 解耦的通用规范见 `service-conventions.md`（core），Client 归属与依赖方向见 `architecture.md`。

> **职责边界：** 本文件是下游集成的**唯一权威**——HTTP 客户端实现（RestClient/RestTemplate）与超时、错误分类、弹性模式、连接池、接口设计、日志、测试配置。

## 1. Design Principle

- **Client 的归属与形态随架构变体**（见 `architecture.md`）：端口式架构为 `application/port/out` 接口 + infrastructure 实现（`{Service}ClientImpl`）；具体类架构为 infrastructure / `client` 包 / 切片内 / 模块 internal 的 `@Component` 具体类（无接口 + Impl 对）
- 使用 `RestClient`（首选，需 `spring-boot-starter-restclient`）或 `RestTemplate` 做 HTTP 调用
- 禁止 Controller 或用例代码在事务方法内直接调用下游，通知等副作用走 Domain Event（见 `service-conventions.md`）
- 方法参数使用 Event DTO 或 record，**禁止超过 3 个原始参数**
- 跨模块同步调用（模块化单体）经对方 `api/` Facade，**不是下游集成**；外部下游 Client 归具体模块私有，不放进共享内核

## 2. RestClient 实现（首选）

**超时是必填项。** RestClient 默认**没有任何超时**，下游挂起会一直占用调用方线程。全局默认值配在 `spring.http.clients.connect-timeout` / `read-timeout`（Boot 4.1；见 `tech-stack.md`），单个下游需要不同值时按下面的模板在自己的 Builder 上设置。

```java
// 配置：收敛为 @ConfigurationProperties（禁止散落 @Value），baseUrl 缺失即启动失败
@Validated
@ConfigurationProperties("app.downstream.{service}")
public record {Service}Properties(
        @NotBlank String baseUrl,
        @DefaultValue("3s") @DurationMin(millis = 100) Duration connectTimeout,
        @DefaultValue("5s") @DurationMin(millis = 100) Duration readTimeout) { }

// Config — infrastructure/config/{Feature}Config.java（具体类架构放项目配置包）
@Configuration
@RequiredArgsConstructor
public class DownstreamConfig {
    private final {Service}Properties properties;

    @Bean
    public RestClient {service}RestClient(RestClient.Builder builder) {
        ClientHttpRequestFactory requestFactory = ClientHttpRequestFactoryBuilder.detect()
                .build(HttpClientSettings.defaults()
                        .withConnectTimeout(properties.connectTimeout())
                        .withReadTimeout(properties.readTimeout()));
        return builder
                .baseUrl(properties.baseUrl())
                .requestFactory(requestFactory)
                .defaultHeader("Content-Type", "application/json")
                .build();
    }
}

// Implementation — 端口式：infrastructure/downstream/{Service}ClientImpl.java（implements port/out 接口）
//                 具体类架构：{Service}Client.java（@Component，无接口）
@Slf4j
@Component
@RequiredArgsConstructor
public class {Service}Client {
    private final RestClient {service}RestClient;

    public boolean sendNotification({Event}Event event) {
        try {
            {service}RestClient.post()
                    .uri("/api/v1/notifications")
                    .body(event)
                    .retrieve()
                    .toBodilessEntity();
            return true;
        } catch (RestClientResponseException ex) {
            // 4xx/5xx：RestClient 默认抛出，不吞状态码；记录后按 §4 分类决策
            log.error("Downstream {service} returned {}: key={}", ex.getStatusCode(), event.key());
            return false;
        } catch (ResourceAccessException ex) {
            log.warn("Downstream {service} unreachable: {}", ex.getMessage());
            return false;
        }
    }
}
```

## 3. RestTemplate 实现（已有项目）

```java
@Bean
public RestTemplate downstreamRestTemplate(RestTemplateBuilder builder) {
    return builder
            .connectTimeout(Duration.ofSeconds(3))   // Boot 3.4+：setConnectTimeout/setReadTimeout 已废弃
            .readTimeout(Duration.ofSeconds(5))
            .build();
}
```

> 已有项目使用 `RestTemplate` 可继续使用。新模块推荐 `RestClient`。

## 4. 错误分类处理

下游 HTTP 错误分为三类，处理策略不同：

| 错误类型 | 异常类 | 处理策略 |
|----------|--------|----------|
| 连接失败/超时 | `ResourceAccessException` | 记录 WARN + 返回 false（瞬态错误，可重试） |
| 客户端错误 (4xx) | `HttpClientErrorException` | 记录 ERROR + 业务决策（参数错误？认证过期？） |
| 服务端错误 (5xx) | `HttpServerErrorException` | 记录 ERROR + 降级处理（可重试/熔断） |

RestClient 默认对 4xx/5xx 抛 `HttpClientErrorException` / `HttpServerErrorException`（均为 `RestClientResponseException` 子类，响应体可用 `getResponseBodyAsString()` 读取）。不写 `onStatus` 时这套默认行为已经够用；`onStatus` 仅用于自定义映射——**handler 内必须抛出异常**，只 log 不抛会替换默认错误处理，错误响应被当作正常返回：

```java
.retrieve()
.onStatus(status -> status.is4xxClientError() || status.is5xxServerError(), (req, res) -> {
    // 抛出时带上下游响应体，否则排查时看不到下游返回了什么
    byte[] body = res.getBody().readAllBytes();
    throw new RestClientResponseException("Downstream {service} error", res.getStatusCode(),
            res.getStatusCode().toString(), res.getHeaders(), body, StandardCharsets.UTF_8);
})
```

> 下游异常的捕获、转换与日志规范见 `exception-handling.md` §3。

## 5. 弹性模式（生产推荐）

使用 Resilience4j 增强下游调用可靠性：

```java
// pom.xml（resilience4j artifact 随 Spring Boot 版本变化：Boot 3.x 为 resilience4j-spring-boot3，
// 更新版本以官方文档为准 —— 引入前必须核对当前 Boot 版本对应的 artifact，勿照抄旧坐标）
// <dependency>
//     <groupId>io.github.resilience4j</groupId>
//     <artifactId>resilience4j-spring-boot3</artifactId>
// </dependency>

@Slf4j
@Component
@RequiredArgsConstructor
public class {Service}Client {
    private final RestClient {service}RestClient;

    @CircuitBreaker(name = "{service}", fallbackMethod = "sendNotificationFallback")
    @Retry(name = "{service}")
    public boolean sendNotification({Event}Event event) {
        // ... RestClient 调用
    }

    private boolean sendNotificationFallback({Event}Event event, Exception ex) {
        log.warn("Circuit breaker/fallback for {service}: {}", ex.getMessage());
        return false;
    }
}
```

```yaml
# application.yml
resilience4j:
  circuitbreaker:
    instances:
      {service}:
        failure-rate-threshold: 50
        slow-call-duration-threshold: 3s
        slow-call-rate-threshold: 80
        wait-duration-in-open-state: 30s
        permitted-number-of-calls-in-half-open-state: 3
  retry:
    instances:
      {service}:
        max-attempts: 3
        wait-duration: 500ms
        retry-exceptions:
          - org.springframework.web.client.ResourceAccessException
```

**重试纪律：** 有副作用的写调用，自动重试必须由可重试条件与副作用幂等性支撑；不支持幂等的下游采用受控人工处理或补偿。

## 6. 连接池配置（生产环境）

默认 RestClient（JDK HttpClient）自带连接复用；只有在需要限制连接池上限、监控或定制复用策略时才切换到 Apache HttpComponents 连接池，并用对应的 `ClientHttpRequestFactoryBuilder` 构造后传给 `RestClient.Builder.requestFactory(...)`。

```java
@Bean
public RestTemplate downstreamRestTemplate(RestTemplateBuilder builder) {
    var httpClient = HttpClients.custom()
        .setMaxConnTotal(50)
        .setMaxConnPerRoute(10)
        .build();

    var factory = new HttpComponentsClientHttpRequestFactory(httpClient);
    factory.setConnectTimeout(Duration.ofSeconds(3));
    factory.setConnectionRequestTimeout(Duration.ofSeconds(2));

    return builder.requestFactory(() -> factory).build();
}
```

## 7. 下游接口设计

```java
// GOOD: 使用 Event DTO/record（端口式为接口，具体类架构为 @Component 具体类）
public class {Service}Client {
    public boolean sendNotification({Event}CreatedEvent event) { ... }
}

// BAD: 超过 3 个原始参数
public boolean sendNotification(Long userId, String username, String email); // 违反规则
```

## 8. 下游调用日志

- **DEBUG 级别**：请求 URL、HTTP 方法、响应状态码
- **ERROR 级别**：调用失败，包含下游服务名称和关键参数（脱敏后）
- **禁止**：记录完整请求体/响应体（可能包含敏感数据）

> 日志规范详见 `logging.md`。

## 9. 测试配置

Production: `app.downstream.{service}.base-url` in `application.yml`
Test: 指向 `http://localhost:${wiremock.server.port}` in `application-test.yml`

### WireMock stub 与 verify

**stub 必须校验请求体结构**：用 `equalToJson` 匹配请求体，`${json-unit.ignore}` 通配符只放动态字段（时间戳、traceId 等），业务关键字段写期望值——全部字段都通配等于没有校验。

```java
// stub
String expectedRequest = """
        { "userId": "${json-unit.ignore}", "eventType": "ORDER_CREATED" }
        """;
stubFor(post(urlEqualTo("/api/v1/notifications"))
        .withHeader(HttpHeaders.CONTENT_TYPE, equalTo(MediaType.APPLICATION_JSON_VALUE))
        .withRequestBody(equalToJson(expectedRequest))
        .willReturn(aResponse().withStatus(200)
                .withHeader(HttpHeaders.CONTENT_TYPE, MediaType.APPLICATION_JSON_VALUE)
                .withBody("""
                        { "result": "accepted" }
                        """)));

// verify：调用次数 + 关键字段
verify(postRequestedFor(urlEqualTo("/api/v1/notifications"))
        .withRequestBody(matchingJsonPath("$.eventType", equalTo("ORDER_CREATED"))));
// 负向场景：verify(0, postRequestedFor(urlEqualTo("/api/v1/notifications")));
```

> WireMock 的 `equalToJson()` 底层使用 json-unit，支持 `${json-unit.ignore}` 占位符进行结构匹配。

项目已采用 `support/mocks/` 模式时沿用其三件套（`MockFileLoader` 加载 `mock-data/` 模板并替换 `${variable}`；`{Service}MockFactory` 封装 stub；`{Service}MockVerifier` 验证调用次数与请求内容）；未预置时直接使用上面的标准 WireMock API。

| 文件 | 用途 | 占位符 |
|------|------|--------|
| `mock-data/request/{service}-{action}.json` | 请求体匹配模板 | `${json-unit.ignore}`（动态字段）、`${variable}`（特定值） |
| `mock-data/response/{service}-{scenario}.json` | 响应体返回模板 | `${variable}`（运行时替换动态值） |

> 通用下游副作用断言见 `testing.md` §7。
