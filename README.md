# 邻声馆·口述史剪辑重复线索

口述史编辑审查两个录音节选是否讲述同一片段，依据已授权的切片给出可复核线索。

## 本地运行

运行环境为 Python 3.11.2。只使用标准库，SQLite 以 WAL 模式保存状态。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app deltas --limit 4
python3 -m app --actor demo-viewer --role viewer search examples/query.json
python3 -m app --actor demo-viewer --role viewer search examples/dirty-query.json
python3 -m app operate examples/operation.json --key sample-operation
python3 -m unittest
```

正常样例首条结果为 `OH-B`。异常样例结果为空或需澄清。

## 业务流程

- 录入匿名化转写
- 对授权片段计算近重复
- 沿人工确认的重复链逐段借用转写，召回直接比对不到的候选
- 复核为重复或独立片段
- 撤销许可后从所有结果方向移除

### 链式借用召回

几版转写直接比对有时找不到重复。系统把人工确认的 `duplicate` 判定连成无向图：从查询节选出发，
沿这些边逐段借用相邻转写，把链上可达、但尚未与查询节选配对复核的节选作为候选返回，并附最短有效
路径（每段带编号、版本、时码和判定编号）。路径上每段都受检索者角色权限限制，版本也必须与判定
吻合；上游转写更新或许可撤销会让相关边失效，存在另一条有效路径时候选仍保留。查询可传
`borrow: false` 只保留传统直接近重复结果。回滚到旧发布时，仍在册节选上版本匹配的有效判定继续
生效。

## HTTP 服务

设置三个不同的 CATALOG_*_TOKEN 后运行 `python3 -m app serve --seed`。使用 Docker 时，也可运行 `docker compose up --build`。默认绑定同机的 8000 端口。

可用接口见 [HTTP 字段](docs/http.md)，上线与回滚规则见 [变更发布](docs/releases.md)。
