---
paths:
  - "**/src/main/**/*.java"
---
# 异常处理规范

> 本文件是异常表达、抛出、捕获与事务回滚的唯一权威。全局 Handler 完整映射、Security/Filter/异步边界见 `docs/guides/spring-boot-recipes.md`；下游错误分类见 `docs/guides/downstream-conventions.md`。

## 1. 表达选型与唯一业务异常模式

| 要表达的内容 | 最佳选型（采用） | 劣化写法（禁止） |
|-------------|------------------|------------------|
| **业务规则违反**：资源不存在、状态流转非法、额度不足。无论在 Entity 领域方法、Service 还是 Checker 抛出 | `throw new BusinessException(ErrorCode.X, args...)`，HTTP 状态由 `ErrorCode.httpStatus` 决定 | 在 Entity 里用 `Assert` / `IllegalStateException` 表达业务拒绝（落 500）；新造 `XxxNotFoundException` 等异常子类 |
| **编程错误 / 内部不变式**：参数为 null、非法组合 | `Assert` / `IllegalArgumentException` / `IllegalStateException`，交兜底 500 | 把编程错误包装成 `BusinessException` 掩盖缺陷 |
| **调用方能恢复的普通分支** | 返回值：`Optional`、结果对象 | 用异常做正常控制流；`catch (BusinessException)` 兜底默认值 |
| **调用方需要按错误分流** | 比对 `ex.getErrorCode()` | 既 `catch` 异常类型又比对 code |

- 全项目统一 **`BusinessException extends RuntimeException` + `ErrorCode` 枚举**；新增业务错误只新增枚举值，禁止新增业务异常子类。
- `ErrorCode` 必须含稳定 `code`、客户端安全 `defaultMessage`、`httpStatus`；按 `{模块号}{错误序号}` 分段（`000`=通用，`001`/`002`=业务模块），成功码取值由 `api-conventions.md` 决定（占位 `{success-code}`）。
- `BusinessException` 的 `args` 仅供日志排查，不得含敏感数据；包装构造器必须保留 cause。

```java
@Getter @RequiredArgsConstructor
public enum ErrorCode {
    SUCCESS("{success-code}", "Success", HttpStatus.OK),
    INTERNAL_ERROR("000001", "Internal server error", HttpStatus.INTERNAL_SERVER_ERROR),
    VALIDATION_ERROR("000002", "Validation failed", HttpStatus.BAD_REQUEST),
    BAD_REQUEST("000003", "Bad request", HttpStatus.BAD_REQUEST),
    NOT_FOUND("000004", "Resource not found", HttpStatus.NOT_FOUND),
    ACCESS_DENIED("000005", "Access denied", HttpStatus.FORBIDDEN),
    UNAUTHORIZED("000006", "Unauthorized", HttpStatus.UNAUTHORIZED),
    VERSION_CONFLICT("000007", "Version conflict", HttpStatus.CONFLICT),
    DATA_CONFLICT("000008", "Data conflict", HttpStatus.CONFLICT),
    USER_NOT_FOUND("001001", "User not found", HttpStatus.NOT_FOUND),
    USER_ALREADY_EXISTS("001002", "User already exists", HttpStatus.CONFLICT);
    private final String code;
    private final String defaultMessage;
    private final HttpStatus httpStatus;
}

public class BusinessException extends RuntimeException {
    @Getter private final ErrorCode errorCode;
    private final Object[] args;
    public BusinessException(ErrorCode errorCode, Object... args) {
        super(errorCode.getDefaultMessage());
        this.errorCode = errorCode;
        this.args = args;
    }
    public BusinessException(ErrorCode errorCode, Throwable cause, Object... args) {
        super(errorCode.getDefaultMessage(), cause);
        this.errorCode = errorCode;
        this.args = args;
    }
}
```

## 2. 抛出与翻译

- Entity 领域方法内的状态守卫同样抛 `BusinessException`；只有不变式被破坏（编程错误）才用 `Assert`。
- Infrastructure 技术异常按契约降级，或翻译为 `BusinessException` 并保留 cause；不向业务层泄漏 SQL / HTTP 客户端异常。
- 未预期异常中间层不兜底捕获；全局返回固定 500 文案，不回显异常消息或堆栈。

```java
// 业务拒绝：状态流转非法是 409，不是 500
public void cancel() {
    if (this.status != Status.CREATED) { throw new BusinessException(ErrorCode.{ENTITY}_CANCEL_NOT_ALLOWED, id); }
    this.status = Status.CANCELLED;
}
```

## 3. 捕获规则

- catch 后只能恢复、转换重抛（保留 cause）或清理后重抛；做不到就不捕获。
- 禁止业务代码 `catch (Exception | RuntimeException | Throwable)` 兜底、catch `Error`、空 catch、只打印或 log 后原样再抛。
- **入口边界例外**：`@Scheduled`、消息 Consumer、`@TransactionalEventListener` 这类没有调用方的入口，允许在方法体顶层 `catch (Exception ex)` 记 ERROR + 告警 + 降级，不得静默吞掉。
- 一次异常只在最终处理点记录一次：4xx WARN 不附堆栈，未预期 5xx ERROR 附完整异常对象；敏感值脱敏。

## 4. 事务与 Web 边界

- `RuntimeException` / `Error` 默认回滚；checked exception 需回滚时显式配置。
- **不得吞掉已导致 rollback-only 的异常**：内层事务已标 rollback-only 后若吞掉异常正常返回，提交时会抛 `UnexpectedRollbackException`。让异常传播，或用有明确语义的 `REQUIRES_NEW`（样例见 guide §1.4）。
- 事务内禁止直接做耗时下游调用；用例层事务细则见 `service-conventions.md`。
- 全项目唯一 `GlobalExceptionHandler` 返回统一 `ApiResponse`；同一异常类型只能有一个 handler。
- 不得启用 `spring.mvc.problemdetails.enabled`；继承 `ResponseEntityExceptionHandler` 必须逐个覆写为 `ApiResponse`，禁止与 ProblemDetail 并存两种错误体。
- 必须显式处理 MVC 内 `AccessDeniedException` → 403；Filter 链认证/授权失败不经过 ControllerAdvice，分别配置 401/403 入口点。
- Bean Validation 失败 → 400；数据完整性/乐观锁冲突 → 409 通用冲突码；兜底异常 → 500。详细异常类型矩阵见 guide。
