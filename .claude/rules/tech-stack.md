---
paths:
  - "**/pom.xml"
  - "**/build.gradle"
  - "**/build.gradle.kts"
  - "**/settings.gradle"
  - "**/settings.gradle.kts"
  - "**/application*.yml"
  - "**/application*.yaml"
  - "**/application*.properties"
  - "**/bootstrap*.yml"
  - "**/bootstrap*.yaml"
  - "**/bootstrap*.properties"
  - "**/src/main/resources/**/*.yml"
  - "**/src/main/resources/**/*.yaml"
  - "**/src/main/resources/**/*.properties"
  - "**/src/test/resources/**/*.yml"
  - "**/src/test/resources/**/*.yaml"
  - "**/src/test/resources/**/*.properties"
---
# Tech Stack

- Java 21（Spring Boot 4 要求 Java 17+，推荐使用 LTS 版本）
- Spring Boot 4.1.x
- Spring Framework 7.x
- Jakarta EE 11（Servlet 6.1 baseline）
- Maven 3.9+
- MySQL 8.0 (production)
- H2 (testing)

## Testing

- JUnit 5
- AssertJ
- RestTestClient + `@AutoConfigureRestTestClient`（Servlet MVC API 测试；禁止为此引入 WebFlux）
- Spring Cloud Contract（与 Spring Boot 4 兼容版本，属 Spring Cloud 2025.1.x release train；具体版本号见 [Supported Versions](https://github.com/spring-cloud/spring-cloud-release/wiki/Supported-Versions)）
- WireMock 3.x（下游 stub）

## Infrastructure

- Lombok（`@Builder`、`@Slf4j`、`@RequiredArgsConstructor`；`@Data` 不用于 Entity 与 DTO）
- Apache Commons Lang 3：非默认依赖。判空与集合工具统一用 Spring 自带的 `StringUtils` / `CollectionUtils`，存量项目已引入时才沿用
- Flyway：SB4 需专用 starter `spring-boot-starter-flyway`（版本由 Spring Boot BOM 管理）。**Flyway 10+ 按数据库拆分模块，MySQL 必须另加 `flyway-mysql`**，否则生产启动报 “No database found to handle jdbc:mysql…”；H2 支持仍在 `flyway-core`，所以测试不会暴露这个缺失
- Spring Data JPA（Hibernate 7）
- Jakarta Validation 3.1（`spring-boot-starter-validation`）
- Jackson 3（SB4 默认 JSON 库，核心包为 `tools.jackson`；`jackson-annotations` 仍为 `com.fasterxml.jackson.annotation`）。默认行为（3.1 实测）：未知字段**静默忽略**（请求字段拼错不报错）；基本类型字段收到 JSON `null` 抛 `MismatchedInputException`（经 MVC 映射为 400），可选数值用包装类型 `Integer` / `Long`
- Spring Web MVC（`spring-boot-starter-webmvc`）
- Spring Security（CSRF configuration per project requirements）
- RestClient / RestTemplate（下游 HTTP 客户端，需 `spring-boot-starter-restclient`；RestClient 为新模块首选，RestTemplate 处理维护模式）

## Starter 模块化（Spring Boot 4 关键变化）

Spring Boot 4 采用模块化设计：每个技术有专用 starter，且每个 starter 配套一个 `-test` starter。

| 旧 starter（SB 3.5） | Spring Boot 4 starter | 说明 |
|----------------------|------------------------|------|
| `spring-boot-starter-web` | `spring-boot-starter-webmvc` | Servlet Web MVC（旧名已 deprecated 但保留） |
| `spring-boot-starter-web-services` | `spring-boot-starter-webservices` | Spring WS |
| `spring-boot-starter-aop` | `spring-boot-starter-aspectj` | AspectJ / AOP |
| `spring-boot-starter-oauth2-*` | `spring-boot-starter-security-oauth2-*` | OAuth2 starter 加 `security-` 前缀 |
| （仅第三方依赖） | `spring-boot-starter-flyway` | Flyway 现需专用 starter |
| （仅第三方依赖） | `spring-boot-starter-restclient` | RestClient/RestTemplate 现需专用 starter |
| `spring-boot-starter-validation` | `spring-boot-starter-validation` | 名称不变，确认显式引入 |

**Test starter 配套规则：** `spring-boot-starter-<tech>-test`（如 `spring-boot-starter-webmvc-test`、`spring-boot-starter-restclient-test`）已传递引入 `spring-boot-starter-test`，无需再单独声明后者。

> 过渡期可用 `spring-boot-starter-classic` / `spring-boot-starter-test-classic` 快速恢复「全部自动配置可用」的类路径以修复 import，但官方建议最终迁移到模块化 starter。

## 下游 HTTP 超时（Boot 4.1 属性已改名）

- **RestClient 默认没有任何超时**：下游挂起会一直占用请求线程。Boot 4.1 的默认超时属性是 `spring.http.clients.connect-timeout` / `spring.http.clients.read-timeout`；Boot 3.4 文档里的 `spring.http.client.connect-timeout` 已不存在，照旧文档写会**静默失效**。
- 基线值 connect 3s / read 5s；单个下游需要不同值时在该 Client 的 `RestClient.Builder` 上单独设置（模板见 `docs/guides/downstream-conventions.md` §2）。

```yaml
spring:
  http:
    clients:
      connect-timeout: 3s
      read-timeout: 5s
```

## 生产配置必填基线（防隐式性能劣化与故障放大）

```yaml
spring:
  lifecycle:
    timeout-per-shutdown-phase: 30s     # 配合 graceful shutdown，保护进行中的事务
  jpa:
    open-in-view: false                 # 默认 true 把连接持有到响应结束，纵容 Controller 层隐式懒加载
    hibernate:
      ddl-auto: validate                # 禁止 update / create；（或 none）
    properties:
      hibernate:
        query:
          fail_on_pagination_over_collection_fetch: true   # 分页 + 集合 JOIN FETCH 直接失败，而非 WARN 后内存分页
server:
  shutdown: graceful
  error:
    include-message: never              # 不向客户端回显异常信息
    include-stacktrace: never
    include-binding-errors: never
```
