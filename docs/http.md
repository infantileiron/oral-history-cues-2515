# HTTP 字段

启动前设置 CATALOG_VIEWER_TOKEN、CATALOG_EDITOR_TOKEN 和 CATALOG_PUBLISHER_TOKEN，三个值须各不相同且至少 24 字符。
通过 Authorization: Bearer … 传递凭据。服务监听回环地址时，可直接从同机调用。各角色可用 CATALOG_<ROLE>_ACTOR 绑定稳定业务账号。

| 方法 | 路径 | 输入或作用 |
|---|---|---|
| GET | /healthz | 运行时版本、SQLite 日志模式和当前发布 |
| GET | /v1/profile | 项目场景、查询样例和操作名称 |
| POST | /v1/search | query 对象和可选 observe 布尔值，记录曝光后返回 impression_id；query 可用 borrow=false 关闭链式借用召回 |
| POST | /v1/feedback | impression_id、item_id、event |
| GET | /v1/deltas | after、ceiling、limit，游标页只含变更元数据 |
| GET | /v1/releases | 版本、策略摘要和草稿状态 |
| POST | /v1/preview | revision、可选 examples 数组 |
| POST | /v1/ingest | 一个或多个具备 id 和单调 sequence 的 events |
| POST | /v1/stage | policy 对象 |
| POST | /v1/publish | revision、expected_generation、可选校验字段 |
| POST | /v1/rollback | expected_generation、target_generation |
| POST | /v1/operate | command、payload、expected_generation |
| GET | /v1/audit | after |
| GET | /v1/measurements | generation |

变更请求需指定 Idempotency-Key。同账号使用相同键重放内容会读回原结果。换内容须换键。
输入错误、未授权、版本冲突分别返回 400、401/403、409。错误响应带 error 和 message。

## 链式借用召回

同一口述史的不同转写版本直接比对可能没有命中。检索时除直接近重复杂交外，还会沿人工判定为
`duplicate` 的配对构成无向图，从查询节选出发逐段借用相邻转写，召回沿链可达、但尚未与查询节选
配对复核的候选。

- 候选按最少跳数（BFS 最短有效路径）返回；`path` 依次列出每段节选的编号、版本、时码和所依据的
  判定编号，首段是查询节选本身，不带判定编号。
- 路径上每段节选都必须对当前角色可见（许可级别在策略 `allowed` 内），且版本与人工判定时的版本
  完全一致。上游转写更新产生新版本后，旧版本判定的边自动失效，经过该边的路径全部不可用；在当前
  版本上重新复核后路径才恢复。
- 撤回许可、时码损坏等导致节选不可见时，相关边同样失效。候选若还存在另一条全部有效的路径，仍会
  保留并返回该最短路径。
- 借用召回的候选 `recall` 为 `borrowed`、`similarity` 为 `null`；直接近重复命中为 `direct` 并带
  相似度，排序在借用候选之前。已与查询节选配对复核的配对不会再次召回。
