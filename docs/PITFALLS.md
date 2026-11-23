# 踩坑与错误码速查

## 飞书任务 / 层级

- **子任务不能留在清单层**：建子任务后必须调用 `remove_tasklist`，否则它会和模块平级显示。创建脚本已自动处理。
- **子任务写不了自定义字段**：被摘出清单后写自定义字段会 `permission_denied`，优先级/终端/进度只能写进说明首行。
- **任务 API 分页**：按 `page_size=100` + `page_token` 翻页，注意 `has_more`。
- **统计单元取叶子**：有子任务的父节点不要计入，否则父子重复计数。

## 飞书卡片

- **体积上限 30KB**：卡片请求体超 30KB 被拒。本工具留 2KB 余量（28KB），超限自动裁剪列表但保留统计数字。
- **Markdown 不支持 `##`/`###` 标题**：会原样显示 `##`，改用粗体 `**...**`。
- **长中文经 `.cmd` 会乱码**：`--content` 传长中文卡片必须直连 `lark-cli.exe`。配置里 `feishu.cli` 用 exe 路径。
- **卡片请求体 JSON**：`--content` 传 `json.dumps(card, ensure_ascii=False)`，不要二次转义。

## 消息发送错误码

| 码 | 含义 | 处理 |
|---|---|---|
| `230013` | Bot has NO availability to this user | 目标用户不在应用机器人可用范围内。开发者后台「版本管理与发布 → 可用范围」加人并发布；或用 `PATCH /open-apis/application/v6/applications/<app_id>/visibility` 设 `is_visible_to_all=true`（需 `admin:app.visibility` 权限）。管理后台的「禁用成员」优先级更高，需一并检查 |
| `230002` | Bot can not be outside the group | 机器人不在目标群里。先把机器人拉进群 |
| `230006` | Bot ability is not activated | 应用未启用机器人能力 |
| `230020` | 触发频率限制 | 同一用户 5 QPS，加休眠或降低频率 |
| `99991672` | app scope not applied | 应用未申请对应权限，去开放平台申请并发版 |

## 可用范围 vs 数据范围 vs 群成员（三个不同概念）

- **可访问数据范围**（通讯录数据权限）：能读取哪些人的数据。
- **机器人可用范围**（visibility）：能给谁发私信。230013 只查这个。
- **群成员**：机器人在不在群里。230002 查这个。

三者相互独立，改一个不会影响另外两个。

## 提醒

- 飞书任务提醒**只锚定截止时间**（`relative_fire_minute`，正数=截止前 N 分钟），一个任务一个提醒。
- **不支持「开始后 N 分钟」**原生提醒；如需近似，用 `fta remind scan` 定点扫描。
- 提醒幂等：先 GET 检查、有则 remove 再 add。

## 发版生效

- 飞书开放平台改权限 / 可用范围后必须**创建版本并发布**，状态为「已发布」才生效，「审核中」不算。
- `lark-cli auth status` 的 bot scope 列表通常不展示应用级权限；申请发版后直接调 API 验证，别只看 auth status。
