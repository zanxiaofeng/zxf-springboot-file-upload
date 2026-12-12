---
paths:
  - "**/src/main/**/*Controller.java"
  - "**/src/main/**/*Request.java"
  - "**/src/main/**/*Response.java"
  - "**/docs/api/**/*.md"
  - "**/openapi*.yml"
  - "**/openapi*.yaml"
  - "**/src/main/**/rest/**/*.java"
---
# API Design Conventions

> 入口组件形态由 `architecture.md` 决定。本文件定义 HTTP 契约；新功能/端点与测试均先读 `docs/guides/testing.md`。

## 1. Resource、Method 与端点建模选型

- Base path `/api/v{version}/{resource-plural}`；资源用复数名词。
- **状态码与典型写法**：POST 创建返回 **`201 Created` + `Location` 响应头**（用 `ServletUriComponentsBuilder.fromCurrentRequest().path("/{id}").buildAndExpand(id).toUri()` 构造，禁止硬编码域名）；PUT 全量更新 / PATCH 部分更新返回 `200`；异步受理 `202`；**DELETE 成功必须返回 `204 No Content` 且无响应体**（`ResponseEntity<Void>`）。
- **业务动作端点选型**：简单属性修改用 PUT/PATCH；**带独立业务语义与专属输入的状态流转**（如取消订单需传 `CancelOrderRequest`、审批拒绝需传原因）优先建模为清晰的子资源动词端点 `POST /api/v1/orders/{id}/cancel`，**禁止把多个互斥动作的参数塞进同一个大而全的 `PUT /orders/{id}` DTO**。
- **错误状态码分界**：`400` 格式/校验错误，`404` 权威数据源确认不存在（读模型尚未追平不得直接等同 404，按 `architecture.md` 新鲜度语义处理），`409` 重复、状态非法或乐观锁版本冲突；业务规则违反用 `400` / `409` / `422` 由 `ErrorCode.httpStatus` 决定，全项目统一。
- **版本演进**：新版本新增 Controller 类（如 `{Entity}V2Controller`），禁止在同一 Controller 里用 `if` 判断版本。

## 2. 统一响应与 Controller 锚点

所有非 204 HTTP 端点返回 `ResponseEntity<ApiResponse<T>>`；成功码是项目级唯一约定，可用 `"000000"` 或 `"SUCCESS"`，不得同项目混用。错误响应使用同一信封并可含字段错误列表。

```json
{
  "code": "000000",
  "data": {},
  "message": null,
  "timestamp": "2026-04-27T12:00:00+08:00",
  "traceId": "abc123"
}
```

错误响应结构（含校验失败明细 `errors[]`，敏感 `rejectedValue` 脱敏为 `"***"`）：

```json
{
  "code": "000002",
  "data": null,
  "message": "Validation failed",
  "timestamp": "2026-04-27T12:00:00+08:00",
  "traceId": "abc123",
  "errors": [
    { "field": "email", "message": "must be a valid email", "rejectedValue": "invalid" }
  ]
}
```

`ApiResponse<T>`（位置由 `architecture.md` 决定）：字段 `code` / `data` / `message` / `timestamp` / `traceId` / `errors`，类上 `@JsonInclude(NON_NULL)`；静态工厂 `success(T data)`、`error(ErrorCode errorCode, String message, String traceId)`、`error(ErrorCode, String, String, List<FieldError> errors)`；内部类 `FieldError{field, message, rejectedValue}`。完整类定义与 Handler 写法见 `docs/guides/spring-boot-recipes.md` §1.1。

Controller 写法（入口与返回类型随 `architecture.md`：UseCase Port / ApplicationService / Service / Handler；Response / Representation / View）：

```java
// 列表：入口只接 Pageable，禁止收裸 page/size 再手写 PageRequest.of（size 无上限会拖全表）
@GetMapping
public ResponseEntity<ApiResponse<Page<{Entity}Response>>> list(@PageableDefault(size = 20) Pageable pageable) {
    return ResponseEntity.ok(ApiResponse.success(useCase.list(pageable)));
}

@GetMapping("/{id}")
public ResponseEntity<ApiResponse<{Entity}Response>> getById(@PathVariable @Positive Long id) {
    return ResponseEntity.ok(ApiResponse.success(useCase.findById(id)));
}

@PostMapping
public ResponseEntity<ApiResponse<{Entity}Response>> create(@Valid @RequestBody Create{Entity}Request request) {
    {Entity}Response created = useCase.create(request);
    URI location = ServletUriComponentsBuilder.fromCurrentRequest().path("/{id}")
            .buildAndExpand(created.id()).toUri();
    return ResponseEntity.created(location).body(ApiResponse.success(created));
}

@DeleteMapping("/{id}")
public ResponseEntity<Void> delete(@PathVariable @Positive Long id) {
    useCase.delete(id);
    return ResponseEntity.noContent().build();
}
```

- null 字段可用 `@JsonInclude(NON_NULL)` 省略；错误定位依赖稳定 `code` 和 `errors[].field`，不依赖可本地化消息文本。
- 敏感字段、数据库内部状态和下游堆栈不得进入响应；Entity 不直接作为 API 出入参。
- Controller 只做协议转换、`@Valid` 触发和用例调用，不做业务判断或 try-catch。

## 3. 参数与分页

- 路径中的实体 ID 必须 `@Positive`；其他参数选择匹配语义的约束；Controller 无需类级 `@Validated`（MVC 内建方法校验）。
- 请求 DTO 字段内聚 Bean Validation；嵌套对象与集合元素按需 `@Valid`，详见 `validation.md`。
- 每个项目只选一种分页模式，由 architecture 明确：
  - Spring Data `Pageable`：用 `@PageableDefault(size = 20)` 设默认页大小，通过全局配置 `spring.data.web.pageable.max-page-size: 100` 限制上限（**注意：`@PageableDefault` 没有 `maxPageSize` 属性，切勿杜撰**）；用例接受 Pageable，Mapper 用 `page.map(...)` 转响应 Page。
  - 手动分页基类：在基类统一 clamp `page >= 0`、`1 <= size <= 100`；不得误以为 `spring.data.web.pageable.max-page-size` 对手动属性绑定生效。
- 列表返回 `ApiResponse<Page<T>>` 或项目统一的等价分页信封，字段至少包含 content、totalElements、totalPages、number、size。

## 4. 契约演进与副作用

- 删除/重命名字段、改变类型或语义属于破坏性变更，使用新版本并存；新增可选字段通常不需升版。
- API 规格必须记录请求/响应、错误语义、权限、下游及事件副作用；跨模块 Facade DTO 与公开事件同样按契约演进。
- 项目采用消费者契约时同步契约定义；未采用时不得仅为满足清单引入新框架。
