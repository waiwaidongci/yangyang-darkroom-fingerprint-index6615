# 暗房底片帧指纹索引操作过程

`make demo` 使用独立临时库。空库中的首次正常决定采用第 1 代数据。排除 `br-42-17-r3` 后立即
进入退化状态。第 2 代撤销该项，回滚到第 1 代的内容产生第 3 代，期间排除持续生效。完成复核
解除排除后，业务决定恢复到初始结果。`stage-rows` 返回接收失败的行位置，`inspect-draft` 可另查隔离摘要。

| 步骤 | 命令 | 核验字段或结果 |
| --- | --- | --- |
| 1 | `stage-rows` | `base_generation` |
| 2 | `inspect-draft` | 已提交 |
| 3 | `publish` | `generation`, `item_count` |
| 4 | `match-film-frame` | `generation`, `gate_epoch`, `decision` |
| 5 | `exclude` | `epoch`, `excluded` |
| 6 | `match-film-frame` | `generation`, `gate_epoch`, `decision` |
| 7 | `match-film-frame` | HTTP 409 |
| 8 | `stage-rows` | `base_generation` |
| 9 | `publish` | `generation`, `item_count` |
| 10 | `rollback` | `generation`, `source_generation` |
| 11 | `match-film-frame` | `generation`, `gate_epoch`, `decision` |
| 12 | `restore` | `epoch`, `excluded` |
| 13 | `match-film-frame` | `generation`, `gate_epoch`, `decision` |
| 14 | `coverage` | `current_generation`, `current_gate_epoch` |

在新库导入 `fixtures/seed.json` 后，可用下列 JSON 对象调用 `match-film-frame`。

```json
{
  "query": {
    "roll": "br-42",
    "tiles": [
      {
        "hash": "1234567890abcdef"
      },
      {
        "hash": "2929292929292929"
      }
    ],
    "max_error_percent": 8
  }
}
```

同一业务输入可以通过 `--input` 读入，或 POST 到 `/v1/actions/match-film-frame`。[HTTP 示例](../examples/actions.http)
按完整操作顺序给出请求。需要验证环境中已返回的回执时，调用 `review-receipt` 并传入回执编号及原始查询。
