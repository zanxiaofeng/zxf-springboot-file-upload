# Spring Boot Recipes

> 全局异常、校验、日志基建或 Java 工具配置时按需阅读；日常编码仍以对应 core 规则为权威。本文件将相关实施细节集中在一处，避免跨多个微型文档查找。

## 1. Exception Boundaries

实现全局异常处理、Security、Filter、异步或调度边界时阅读。业务抛出/捕获规则见 `exception-handling.md`。

### 1.1. 唯一 MVC 出口

- 全项目唯一 `GlobalExceptionHandler`，位置由 `architecture.md` 决定；返回 `ResponseEntity<ApiResponse<Void>>` 并携带 `X-Trace-Id`。
- 同一异常类型只声明一个 `@ExceptionHandler`；handler 自身不得因 `rejectedValue`、`message` 等可空值再次失败。

`ApiResponse<T>` 完整定义（与 `api-conventions.md` §2 的两个 JSON 一一对应）：

```java
@Getter
@Builder
@JsonInclude(JsonInclude.Include.NON_NULL)
public class ApiResponse<T> {
    private final String code;
    private final T data;
    private final String message;
    private final OffsetDateTime timestamp;
    private final String traceId;
    private final List<FieldError> errors;

    public static <T> ApiResponse<T> success(T data) {
        return ApiResponse.<T>builder().code(ErrorCode.SUCCESS.getCode()).data(data)
                .timestamp(OffsetDateTime.now()).build();
    }

    public static <T> ApiResponse<T> error(ErrorCode errorCode, String message, String traceId) {
        return ApiResponse.<T>builder().code(errorCode.getCode()).message(message).traceId(traceId)
                .timestamp(OffsetDateTime.now()).build();
    }

    public static <T> ApiResponse<T> error(ErrorCode errorCode, String message, String traceId,
                                           List<FieldError> errors) {
        return ApiResponse.<T>builder().code(errorCode.getCode()).message(message).traceId(traceId)
                .errors(errors).timestamp(OffsetDateTime.now()).build();
    }

    @Builder @Getter
    public static class FieldError {
        private final String field;
        private final String message;
        private final Object rejectedValue;
    }
}
```

Handler 骨架（`X-Trace-Id` 取自 MDC，由 §3.1 的 Filter 写入）：

```java
@Slf4j
@RestControllerAdvice
public class GlobalExceptionHandler {
    private static final Set<String> SENSITIVE_FIELDS = Set.of("password", "token", "secret", "apiKey");

    @ExceptionHandler(BusinessException.class)
    public ResponseEntity<ApiResponse<Void>> handleBusiness(BusinessException ex) {
        ErrorCode code = ex.getErrorCode();
        log.warn("Business rejected: code={}, args={}", code.getCode(), Arrays.toString(ex.getArgs()));
        return ResponseEntity.status(code.getHttpStatus())
                .header("X-Trace-Id", MDC.get("traceId"))
                .body(ApiResponse.error(code, code.getDefaultMessage(), MDC.get("traceId")));
    }

    @ExceptionHandler(MethodArgumentNotValidException.class) // @Valid @RequestBody 校验失败
    public ResponseEntity<ApiResponse<Void>> handleValidation(MethodArgumentNotValidException ex) {
        List<ApiResponse.FieldError> errors = ex.getBindingResult().getFieldErrors().stream()
                .map(e -> ApiResponse.FieldError.builder()
                        .field(e.getField())
                        .message(e.getDefaultMessage())
                        .rejectedValue(SENSITIVE_FIELDS.contains(e.getField()) ? "***" : e.getRejectedValue()) // 敏感字段脱敏
                        .build())
                .toList();
        return ResponseEntity.status(ErrorCode.VALIDATION_ERROR.getHttpStatus())
                .header("X-Trace-Id", MDC.get("traceId"))
                .body(ApiResponse.error(ErrorCode.VALIDATION_ERROR, "Validation failed", MDC.get("traceId"), errors));
    }

    @ExceptionHandler(AccessDeniedException.class) // 必须显式声明，否则 @PreAuthorize 403 会落入 Exception 兜底变 500
    public ResponseEntity<ApiResponse<Void>> handleAccessDenied(AccessDeniedException ex) {
        log.warn("Access denied: {}", ex.getMessage());
        return ResponseEntity.status(HttpStatus.FORBIDDEN)
                .header("X-Trace-Id", MDC.get("traceId"))
                .body(ApiResponse.error(ErrorCode.ACCESS_DENIED, ErrorCode.ACCESS_DENIED.getDefaultMessage(), MDC.get("traceId")));
    }

    @ExceptionHandler(Exception.class)
    public ResponseEntity<ApiResponse<Void>> handleUnexpected(Exception ex) {
        log.error("Unexpected system error", ex); // 完整异常对象放最后，绝不向客户端回显 ex.getMessage()
        return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                .header("X-Trace-Id", MDC.get("traceId"))
                .body(ApiResponse.error(ErrorCode.INTERNAL_ERROR, ErrorCode.INTERNAL_ERROR.getDefaultMessage(), MDC.get("traceId")));
    }
}
```

### 1.2. 映射矩阵

| 异常/类别 | HTTP | ErrorCode/说明 |
|-----------|------|----------------|
| BusinessException | ErrorCode.httpStatus | 使用其稳定 code 和安全文案 |
| MethodArgumentNotValidException | 400 | RequestBody 校验失败；敏感 rejectedValue 脱敏 |
| HandlerMethodValidationException | 400 | Controller 参数内建方法校验失败 |
| MethodValidationException | 400 | Service AOP 方法校验失败；明细只记日志 |
| ConstraintViolationException | 400 | 编程式或残留校验链；甄别是否应迁移 |
| BindException | 400 | ModelAttribute 表单绑定 |
| 缺参、类型转换、JSON 不可读 | 400 | 不回显原始敏感值或内部解析细节 |
| 不支持的 method / media type | 405 / 415 | 使用通用 BAD_REQUEST 或项目等价码 |
| NoResourceFoundException | 404 | 无匹配静态资源/路由 |
| MaxUploadSizeExceededException | 413 | 上传过大 |
| AccessDeniedException | 403 | **必须显式处理，避免被兜底转为 500** |
| DataIntegrityViolationException | 409 | 通用冲突码，不猜具体实体语义 |
| OptimisticLockingFailureException | 409 | VERSION_CONFLICT |
| Exception 兜底 | 500 | INTERNAL_ERROR；固定文案 + 完整服务端堆栈 |

- Controller 方法参数上的约束违规（如 `@PathVariable @Positive`）由 MVC 内建校验抛 `HandlerMethodValidationException`，**不是** `ConstraintViolationException`；只声明后者的旧式 handler 永不命中，违规会落 500。
- 生产配置基线（`server.error.include-*`、graceful shutdown）见 `tech-stack.md`。

### 1.3. DispatcherServlet 之外

- Filter 在 MVC 之前执行，异常不被 ControllerAdvice 捕获：Filter 内写出统一错误体，或委托 HandlerExceptionResolver。
- Interceptor preHandle 异常可进入 MVC advice，不与 Filter 混淆。
- Security Filter 链认证失败由 AuthenticationEntryPoint 返回 401，授权失败由 AccessDeniedHandler 返回 403；响应体与 ApiResponse 对齐。
- `@PreAuthorize` 在 MVC 内抛出的 AccessDeniedException 则由 GlobalExceptionHandler 显式处理。

```java
// Filter 内自处理：写出与 ApiResponse 一致的错误体（jsonMapper 为注入的项目统一 JSON Mapper）
} catch (Exception ex) {
    log.error("Filter error", ex);
    response.setStatus(HttpStatus.INTERNAL_SERVER_ERROR.value());
    response.setContentType(MediaType.APPLICATION_JSON_VALUE);
    response.getWriter().write(jsonMapper.writeValueAsString(
            ApiResponse.error(ErrorCode.INTERNAL_ERROR, ErrorCode.INTERNAL_ERROR.getDefaultMessage(), MDC.get("traceId"))));
}
// 或委托 advice：构造器注入 HandlerExceptionResolver，调用 resolver.resolveException(request, response, null, ex);

// SecurityConfig：401 / 403 入口点同样输出 ApiResponse 错误体
http.exceptionHandling(handling -> handling
        .authenticationEntryPoint((request, response, authException) ->
                writeApiResponse(response, HttpStatus.UNAUTHORIZED, ErrorCode.UNAUTHORIZED))   // 未认证
        .accessDeniedHandler((request, response, accessDeniedException) ->
                writeApiResponse(response, HttpStatus.FORBIDDEN, ErrorCode.ACCESS_DENIED)));    // 已认证但无权限
```

### 1.4. 异步、调度与提交后监听

| 场景 | 陷阱 | 规则 |
|------|------|------|
| `@Async void` 方法 | 异常静默丢失（无调用方可接收） | 实现 `AsyncConfigurer#getAsyncUncaughtExceptionHandler` 记 ERROR；有返回值的 `Future`/`CompletableFuture` 在 `get()`/`join()` 处检查异常 |
| `@Scheduled` | 异常中断本次执行，且没有客户端接收 | 方法体内 catch + ERROR 日志 + 告警（见 `exception-handling.md` §3 的入口边界例外） |
| `@TransactionalEventListener(AFTER_COMMIT)` | 异常不影响已提交事务，但会打 ERROR 噪音 | listener 内自行捕获，按业务决定重试/告警/补偿或丢弃 |

- 回滚规则与 rollback-only 不可吞的约束见 `exception-handling.md` §4，事务内下游调用禁令见 `service-conventions.md`。

```java
// BAD：内层事务已抛 RuntimeException 并被标为 rollback-only，这里吞掉后正常返回，提交时抛 UnexpectedRollbackException
@Transactional
public void process(Long id) {
    try { innerService.save(id); }
    catch (BusinessException ex) { log.warn("skip: {}", id); }   // 方法返回后提交即炸
}

// GOOD：审计日志等必须落库的写入用独立事务，不随主流程回滚
@Transactional(propagation = Propagation.REQUIRES_NEW)
public void recordAudit({Entity}PlacedEvent event) { auditLogRepository.save(toLog(event)); }
```

## 2. Validation Recipes

日常职责判断见 `validation.md`。本指南只在实现对应机制时阅读。

### 2.1. `@Valid` 与 `@Validated`

- `@Valid`：级联验证嵌套对象，不支持分组。
- `@Validated`：激活 Spring 方法校验、指定分组、触发 ConfigurationProperties 绑定后校验。
- Controller 使用 MVC 内建方法校验时无需类级 `@Validated`；Service 需要参数约束时必须类级 `@Validated`。
- 返回值校验按需在具体方法上声明，不全局开启（`MethodValidationPostProcessor#setValidateReturnedValue`）。
- Spring Boot 4 自动配置 MethodValidationPostProcessor，不重复声明 Bean；Spring Framework 支持具体类代理，不为校验强抽接口。

```java
@Validated
@Service
public class {Entity}Service {
    public {Entity}Response find(@NotNull @Positive Long id) { ... }
}
```

### 2.2. 验证组与顺序

- Create/Update 只有少量约束差异时可使用 group；字段集差异大时优先拆 record。
- Controller 用 `@Validated(Group.class)` 激活分组，嵌套对象仍需 `@Valid`。
- **分组 + 嵌套对象的静默失效**：按 `Create` 组校验时，嵌套对象上属于 Default 组的约束不会执行，必须用 `@ConvertGroup` 转换分组。
- `@GroupSequence` 只控制执行顺序，不替代业务输入建模。
- 默认一次收集全部冲突；Hibernate `fail_fast` 是可选优化，不设全局默认。

```java
public interface Create { }

public record CreateOrderRequest(
        @NotNull @Positive Long userId,
        @Valid @NotNull @ConvertGroup(from = Default.class, to = Create.class) AddressDTO address) { }

// 仅 id 约束不同时的最小分组：id 由路径绑定，Create 必须为空、Update 必须有值
public record {Entity}Request(
        @Null(groups = Create.class) @NotNull(groups = Update.class) Long id,
        @NotBlank String name) { }
```

### 2.3. ConfigurationProperties 模板

```java
@Validated
@ConfigurationProperties("app.{feature}")
public record {Feature}Properties(
        @NotBlank String host,
        @DefaultValue("30") @Positive int timeoutSeconds,
        @Valid @DefaultValue Pool pool) {
    public record Pool(@Min(1) int maxTotal) { }
}
```

- 配置类必须注册才生效，三选一：`@ConfigurationPropertiesScan`（推荐）、`@EnableConfigurationProperties({Feature}Properties.class)`、`@Configuration` + `@Bean`。未注册时绑定和校验都不执行。
- 缺少 `@Validated` 不执行约束；嵌套配置缺 `@Valid` 会被静默跳过。`@NestedConfigurationProperty` 与配置元数据处理器只生成元数据，**不能**触发嵌套校验。
- 不在 compact constructor 用 Assert 替代注解；跨字段约束使用类级 constraint 或 `@AssertTrue`。
- `@DefaultValue` 仅用于构造器参数；setter 绑定使用字段初始化。键存在但为空不等于键缺失，占位符解析语义以当前 Boot 文档为准。
- 关键配置不给默认值；有合理默认的必填项才使用 DefaultValue；可选项保留可空语义。
- Duration 使用 Hibernate Validator `@DurationMin` / `@DurationMax`（属性为小写 `millis` / `seconds` / `minutes` 等），必要时用 `@DurationUnit` 指定无后缀默认单位。
- 绑定失败从 FailureAnalyzer 的 Property、Origin、Reason 定位；敏感字段排除 toString。

### 2.4. 消息外化

```java
public record Create{Entity}Request(
        @NotBlank(message = "{entity.name.notBlank}")
        @Size(max = 64, message = "{entity.name.size}") String name) { }
```

```properties
entity.name.notBlank=Name must not be blank
entity.name.size=Name length must be at most {max}
```

- 消息键采用 `<domain>.<field>.<constraint>`，资源文件为 `src/main/resources/ValidationMessages.properties`。
- 占位符可使用约束属性与 validatedValue；对外契约依赖稳定字段名和错误码，不断言本地化文案全文。

### 2.5. 命令式契约

- 非 Spring 管理的 Entity/VO 使用 `Objects.requireNonNull` 或 Spring Assert；消息包含参数名与约束，实际值仅在安全时输出。
- Java `assert` 仅用于内部逻辑假设，不能校验外部输入。
- 业务语义拒绝产生 BusinessException；契约/编程错误产生 IllegalArgumentException、IllegalStateException 或 NPE，由全局兜底处理。

### 2.6. DTO 四件套与 Mapper 锚点

```java
// 创建请求：必填字段带约束；更新请求：字段可选，null = 不更新
public record Create{Entity}Request(
        @NotBlank(message = "{entity.name.notBlank}") @Size(min = 2, max = 50) String name,
        @NotNull @Positive {EntityType} type) { }
public record Update{Entity}Request(@Size(min = 2, max = 50) String name) { }

// 响应 DTO：不带校验注解；查询条件：所有字段可选
public record {Entity}Response(Long id, String name, {Entity}Status status, OffsetDateTime createdAt) { }
public record {Entity}Query(String name, {Entity}Status status) { }

@Component
public class {Entity}Mapper {
    public {Entity} toEntity(Create{Entity}Request request) {
        return {Entity}.builder().name(request.name()).build();
    }
    public {Entity}Response toResponse({Entity} entity) {
        return new {Entity}Response(entity.getId(), entity.getName(), entity.getStatus(), entity.getCreatedAt());
    }
    public Page<{Entity}Response> toResponsePage(Page<{Entity}> page) { return page.map(this::toResponse); }
}
```

### 2.7. 格式约束选型与自定义约束模板

| 需求 | 采用（Hibernate Validator，开箱即用） | 劣化写法（禁止） |
|------|--------------------------------------|------------------|
| UUID 格式 | `@UUID` | 手写正则 `@Pattern` |
| URL 格式 | `@URL(protocol = "https")` | 手写正则，或不限协议 |
| 长度按 Unicode 码点（含 emoji） | `@CodePointLength(max = 10)` | `@Size`（按 `char` 计数，emoji 算 2，与库列长度不一致） |
| 集合元素唯一 | `@UniqueElements` | 手写去重比较 |
| 手机号、业务编码等领域格式 | 自定义约束（下方模板） | 在 Service 里手写正则判断 |

```java
@Target({ElementType.FIELD, ElementType.RECORD_COMPONENT, ElementType.PARAMETER})
@Retention(RetentionPolicy.RUNTIME)
@Constraint(validatedBy = PhoneValidator.class)
@Documented
public @interface Phone {
    String message() default "{validation.phone.invalid}";   // 消息键外化到 ValidationMessages.properties
    Class<?>[] groups() default { };
    Class<? extends Payload>[] payload() default { };
}

public class PhoneValidator implements ConstraintValidator<Phone, String> {
    private static final Pattern PATTERN = Pattern.compile("^1[3-9]\\d{9}$");

    @Override
    public boolean isValid(String value, ConstraintValidatorContext ctx) {
        return value == null || PATTERN.matcher(value).matches();   // null 交给 @NotNull / @NotBlank
    }
}
```

需要报告多条错误时：`ctx.disableDefaultConstraintViolation()` + `ctx.buildConstraintViolationWithTemplate("...").addConstraintViolation()`。校验器内禁止注入 Repository / Service 查库（见 `validation.md` §1）。

## 3. Logging Recipes

日常日志写法见 `logging.md`。实现 MDC、结构化日志或脱敏组件时阅读本指南。

### 3.1. MDC / Trace ID

- Servlet Filter 为每个请求生成或接收 `traceId`，写入 MDC，并设置响应 `X-Trace-Id`。
- 上游 `traceId` 仅接受 `[A-Za-z0-9_-]{8,128}`，防止日志注入和响应头 CRLF；不合法则生成新值。
- Filter 标 `@Order(Ordered.HIGHEST_PRECEDENCE)` 最先执行，否则排在它之前的 Filter / Security 日志没有 traceId。
- 在 `finally` 中清理 MDC，防止容器线程复用造成串请求；`GlobalExceptionHandler` 同样返回 `traceId`。
- 异步、消息与下游传播分别验证，不假设 ThreadLocal 自动跨线程。

```java
@Component
@Order(Ordered.HIGHEST_PRECEDENCE)
public class TraceIdFilter extends OncePerRequestFilter {
    private static final Pattern SAFE_TRACE_ID = Pattern.compile("^[A-Za-z0-9_-]{8,128}$");

    @Override
    protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain)
            throws ServletException, IOException {
        String incoming = req.getHeader("X-Trace-Id");
        String traceId = (incoming != null && SAFE_TRACE_ID.matcher(incoming).matches())
                ? incoming : UUID.randomUUID().toString().replace("-", "");
        MDC.put("traceId", traceId);
        res.setHeader("X-Trace-Id", traceId);
        try {
            chain.doFilter(req, res);
        } finally {
            MDC.remove("traceId");
        }
    }
}
```

### 3.2. Spring Boot 4 结构化日志

```yaml
logging:
  structured:
    format:
      console: logstash
      file: logstash
```

合法格式 id 为 `ecs` / `gelf` / `logstash`，不要把 `json` 当作 id。本地/CI 可使用普通格式，预发/生产按平台选择结构化格式。需要自定义字段时先使用 Boot 原生能力，再评估 logstash encoder 等额外依赖。

### 3.3. 脱敏工具模板

工具类可以选择项目统一的 `@UtilityClass` 或手写 final/private 构造器；以下仅展示行为，不要求项目新建重复工具。

```java
public static String mask(String value, int visiblePrefix) {
    if (value == null || value.length() <= visiblePrefix) {
        return "***";
    }
    return value.substring(0, visiblePrefix) + "****";
}

public static String maskMiddle(String value, int prefix, int suffix) {
    if (value == null || value.length() <= prefix + suffix) {
        return "***";
    }
    return value.substring(0, prefix) + "****" + value.substring(value.length() - suffix);
}

public static String maskAll(String value) {
    return "***";
}
```

| 数据类型 | 调用 | 效果示例 |
|----------|------|----------|
| 手机号 | `MaskUtils.maskMiddle(phone, 3, 4)` | `138****1234` |
| 证件号 | `MaskUtils.maskMiddle(idNumber, 4, 4)` | `1101**********1234` |
| 姓名 | `MaskUtils.mask(name, 1)` | `张****` |
| password、secret、token、apiKey、Cookie、Authorization | `MaskUtils.maskAll(value)` | `***` |

- 银行卡、证件号、手机号等按业务最小可见位脱敏；健康数据等敏感信息默认不记录。
- 不记录完整请求/响应体；错误日志中的 FieldError rejectedValue 与下游错误报文同样需脱敏。
- 工具必须处理 null、短字符串和越界；不要在各调用点内联 substring。

## 4. Java Tooling

仅在配置构建、NullAway、Lombok 或并发工具时阅读；日常编码约束见 `java-coding-standard.md`。

### 4.1. NullAway 渐进接入

- 新包从第一天使用 JSpecify `@NullMarked`；存量包逐个标注、逐个提交，禁止全仓库一次开启。
- 先 warn 后 ERROR；`NullAway:AnnotatedPackages` 限定范围，按当前 NullAway 文档启用 JSpecify 模式。
- Maven 同时需要 Error Prone 及 JDK 编译器模块的 `--add-exports` / `--add-opens`；版本和参数以所用 JDK/Error Prone 官方文档为准。
- 静态分析管内部契约，Bean Validation 管外部输入，二者互补不替代。
- `lombok.addNullAnnotations = jspecify` 仅在 NullAway 与生成代码对外 Null 契约确有需要时启用，并重跑静态分析验证。

### 4.2. 依赖与工具选择

- 优先 JDK 与 Spring 工具，再考虑 Lombok、Apache Commons 具体模块或其他按需依赖。
- 版本统一由 Spring Boot BOM 或项目 BOM 管理；引入前检查依赖树，构建文件中说明非显而易见依赖的用途。
- 不额外引入 commons-fileupload 处理 MultipartFile，不引入 commons-logging 替代 SLF4J。
- HTTP 新代码优先 Spring RestClient 或 JDK HttpClient；Bean 属性复制可用 Spring BeanUtils，避免混淆 Apache Commons BeanUtils。
- **本地缓存 / 限流**：用 Caffeine（`Caffeine.newBuilder().maximumSize(..).expireAfterWrite(..)`）与 Resilience4j `RateLimiter`；禁止手写 `ConcurrentHashMap` 当缓存（无界增长、无过期）。
- 工具类可手写 `final` + private 构造器，或使用 Lombok `@UtilityClass`，项目内统一。Lombok 生成成员不要 static import；AssertJ、Mockito 与手写静态方法不受此限制。

### 4.3. 并发与上下文

- 按项目实测启用 `spring.threads.virtual.enabled=true`；手动创建时使用 `Executors.newVirtualThreadPerTaskExecutor()`，虚拟线程不做池化。
- 虚拟线程仍可能因 `synchronized`、native/foreign 调用等发生 carrier pinning；先测量再重构，不把 ReentrantLock 当作所有场景的机械替代。
- Future/CompletableFuture 必须消费并检查失败；异步任务和定时任务需要明确异常处理与关闭策略。

```java
try (var executor = Executors.newVirtualThreadPerTaskExecutor()) {   // try-with-resources 自动 close，替代手写 shutdown 样板
    Future<String> result = executor.submit(() -> client.fetch(key));
    String body = result.get();        // 必须消费结果，让任务里的失败在这里暴露
}
```

- 请求上下文优先使用当前 JDK 已正式支持且项目验证过的机制；Scoped Values 仅在项目 JDK 版本提供正式 API 时使用，预览特性不得无显式决策进入生产。
- ThreadLocal 必须在 finally 清理；跨线程传播需显式配置并验证，不能假设 MDC、SecurityContext 自动传播。
