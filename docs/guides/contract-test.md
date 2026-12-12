# Contract Test Guide

> **职责边界：** 本文件定义契约测试的目录结构、Groovy DSL 模板、Base Test 类、Checklist。测试分层与包结构见 `docs/guides/testing.md`，API 设计规范（URL/Method/状态码）见 `api-conventions.md`。

## Contract Test vs API Test

| 维度 | API Test | Contract Test |
|------|----------|---------------|
| 目的 | 验证**行为**（代码做了什么） | 验证**接口**（API 长什么样） |
| 运行方式 | RestTestClient + RANDOM_PORT | MockMvc + RestAssuredMockMvc |
| 数据 | @Sql 种子数据 + JSON fixtures | 内联或文件引用的固定数据 |
| 产出 | 测试结果 | 消费者端 Stub（供其他服务使用） |

Contract test 保证 API 契约不变，即 URL、HTTP 方法、请求/响应结构保持稳定。

## Directory

契约定义（groovy）位于 `src/test/resources/contracts/`：
```
src/test/resources/contracts/
└── {entity}/
    ├── shouldCreate{Entity}.groovy
    ├── shouldReturn{Entity}ById.groovy
    ├── shouldReturn404When{Entity}NotFound.groovy
    ├── shouldRejectInvalidCreate{Entity}.groovy
    ├── shouldUpdate{Entity}.groovy
    └── shouldDelete{Entity}.groovy
```

Contract 测试 Java 类放 `contract/` 包（验证契约 + 生成消费者端 Stub）：
```
src/test/java/{base-package}/contract/
├── ContractBaseTest.java           # 基类：@SpringBootTest + MockMvc setup
└── {Entity}ContractTest.java       # extends ContractBaseTest
```

## Groovy DSL Templates

所有响应体必须匹配目标架构 `api-conventions.md` 定义的 `ApiResponse<T>` 结构与字段空值策略。

### 契约 helper（模板依赖，缺失即编译失败）

下面模板用到的 `positiveInt()` / `nonEmpty()` / `iso8601WithOffset()` 不是框架自带的，必须先在契约文件顶部定义（每个契约文件一份，或抽到项目统一的 helper 后引入）：

```groovy
String positiveInt() { '[1-9]\\d*' }
String nonEmpty() { '.+' }
String iso8601WithOffset() { '\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}(\\.\\d+)?(Z|[+-]\\d{2}:\\d{2})' }
```

> **`{success-code}` 是模板占位符，落地时必须替换为当前架构 API 规范定义的成功 code；错误 code 以 `exception-handling.md` 为准。本文件不维护第二套响应码。**

### Create (POST 201)
```groovy
Contract.make {
    description("should create a {entity} successfully")
    request {
        method POST()
        url "/api/v1/{resources}"
        headers { header("Content-Type", "application/json") }
        body(file("request-create.json"))
    }
    response {
        status 201
        headers {
            header("Content-Type", "application/json")
            header("Location", regex("/api/v1/{resources}/\\d+"))
        }
        body([
            code: "{success-code}",
            data: [
                id       : $(regex(positiveInt())),
                name     : $(regex(nonEmpty())),
                status   : "ACTIVE",
                createdAt: $(regex(iso8601WithOffset()))
            ],
            timestamp: $(regex(iso8601WithOffset()))
        ])
    }
}
```

### Get by ID (GET 200)
```groovy
Contract.make {
    description("should return {entity} by id")
    request {
        method GET()
        url "/api/v1/{resources}/1"
    }
    response {
        status 200
        headers { header("Content-Type", "application/json") }
        body([
            code: "{success-code}",
            data: [
                id       : 1,
                name     : "test-name",
                status   : "ACTIVE",
                createdAt: $(regex(iso8601WithOffset()))
            ],
            timestamp: $(regex(iso8601WithOffset()))
        ])
    }
}
```

### Not Found (GET 404)
```groovy
Contract.make {
    description("should return 404 when {entity} not found")
    request {
        method GET()
        url "/api/v1/{resources}/99999"
    }
    response {
        status 404
        headers { header("Content-Type", "application/json") }
        body([
            code     : "001001",
            message  : $(regex(nonEmpty())),
            timestamp: $(regex(iso8601WithOffset()))
        ])
    }
}
```

### Invalid Create (POST 400)
```groovy
Contract.make {
    description("should reject invalid {entity} creation")
    request {
        method POST()
        url "/api/v1/{resources}"
        headers { header("Content-Type", "application/json") }
        body([ name: "" ])
    }
    response {
        status 400
        headers { header("Content-Type", "application/json") }
        body([
            code     : "000002",
            message  : $(regex(nonEmpty())),
            timestamp: $(regex(iso8601WithOffset()))
        ])
    }
}
```

### Update (PUT 200)
```groovy
Contract.make {
    description("should update {entity} successfully")
    request {
        method PUT()
        url "/api/v1/{resources}/1"
        headers { header("Content-Type", "application/json") }
        body(file("request-update.json"))
    }
    response {
        status 200
        headers { header("Content-Type", "application/json") }
        body([
            code: "{success-code}",
            data: [
                id       : 1,
                name     : $(regex(nonEmpty())),
                status   : "ACTIVE",
                createdAt: $(regex(iso8601WithOffset()))
            ],
            timestamp: $(regex(iso8601WithOffset()))
        ])
    }
}
```

### Delete (DELETE 204)

> **DELETE 返回 204 No Content，无响应体。** 与 `api-conventions.md` DELETE Convention 一致。

```groovy
Contract.make {
    description("should delete {entity} successfully")
    request {
        method DELETE()
        url "/api/v1/{resources}/1"
    }
    response {
        status 204
    }
}
```

## Base Test Class

```java
package {base-package}.contract;

@SpringBootTest(classes = {Project}Application.class, webEnvironment = MOCK)
@AutoConfigureMockMvc                   // SB4：@SpringBootTest 不再自动提供 MockMvc
@ActiveProfiles("test")
@Sql(scripts = "/sql-data/cleanup/cleanup-all.sql", executionPhase = BEFORE_TEST_METHOD)
@Sql(scripts = "/sql-data/init/data.sql")
public abstract class ContractBaseTest {
    @Autowired  // 测试基类允许字段注入(Spring Test 业内惯例);生产代码必须构造器注入
    private WebApplicationContext webApplicationContext;

    @BeforeEach
    void setup() {
        RestAssuredMockMvc.mockMvc(
            MockMvcBuilders.webAppContextSetup(webApplicationContext).build()
        );
    }
}
```

**注意：** Base test class 需要使用 `@Sql` 加载种子数据，确保 contract 验证时有数据可用。

## Checklist
- [ ] 响应体结构与字段空值策略匹配当前架构的 `api-conventions.md`
- [ ] 所有 `{success-code}` 占位符已替换为当前架构 API 规范定义的成功 code；错误 code 与 `exception-handling.md` 一致
- [ ] DELETE 契约返回 204 No Content，无响应体
- [ ] Request/Response 字段匹配项目实际维护的 API 规格
- [ ] 使用 regex 处理动态值（id、timestamp、email）
- [ ] 覆盖本次新增/变更端点的 success 与有业务意义的 error 场景，不为未实现的 CRUD 操作补造契约
- [ ] 按项目实际契约测试命令完成验证；命令不存在或环境未执行时明确报告
