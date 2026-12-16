# 配置字段参考

## config/settings.yaml

| 路径 | 类型 | 说明 |
|---|---|---|
| `feishu.cli` | str | lark-cli 可执行文件路径。Windows 建议 `.exe`；长中文卡片经 `.cmd` 会乱码 |
| `feishu.identity` | str | 默认调用身份 `user` / `bot` |
| `feishu.self_open_id` | str | `--to-me` 与面板测试卡片的收件人 |
| `feishu.tasklist.name` | str | 任务清单名称（模糊匹配） |
| `feishu.tasklist.guid` | str | 任务清单 guid，填了则优先于 name |
| `feishu.tasklist.module_prefixes` | list | 顶层 summary 命中任一前缀即视为版本模块；用你自己的版本标记 |
| `feishu.base.token` | str | 多维表格 app token（同步表用，可留空） |
| `feishu.base.domain` | str | 飞书租户域名，用于拼卡片查看按钮 |
| `feishu.base.tables.sync_daily` | str | 日报同步表 table id |
| `feishu.base.tables.sync_weekly` | str | 周报同步表 table id |
| `feishu.base.views.daily` / `weekly` | str | 对应视图 id |
| `feishu.custom_fields.*` | str | 自定义字段的实际名称（归档/版本号/功能模块/进度/优先级/终端） |
| `project.archive` / `version` / `feature` / `progress` | str | 计划未覆盖时的默认选项值，必须是字段里已存在的选项 |
| `project.priority` / `term` | str | 默认优先级与终端 |
| `project.users` | map | 负责人姓名 → open_id |
| `schedule.workdays` | list[int] | 工作日参考值，周一=1 … 周日=7（实际判定见下项） |
| `schedule.skip_holidays` | bool | 是否按法定工作日运行，默认 `true`。判定走 `src/fta/calendar_cn.json`（周末 + 法定节假日 + 调休补班），置 `false` 则退回「只看周一到周五」 |
| `schedule.morning` / `evening` | str | 推送时间锚点（供定时任务参考） |
| `cards.max_bytes` | int | 卡片体积安全线，默认 28672（飞书硬上限 30720） |
| `cards.per_group_limit` | int | 单分类最多列出条数 |
| `cards.total_lines_limit` | int | 单卡任务行总数上限 |

节假日数据不在 settings 里，而是独立文件 `src/fta/calendar_cn.json`：每年国务院公布下一年安排后，往里追加一个年份即可，无需改代码。未收录年份会自动降级为「只跳周六日」并在 stderr 告警，不会报错中断。

## config/recipients.json

```json
{
  "daily": {
    "name": "每日日报",
    "schedule": "工作日 18:30",
    "mode": "fixed",
    "targets": [
      { "type": "user", "id": "ou_xxx", "name": "成员甲" },
      { "type": "chat", "id": "oc_xxx", "name": "示例群" }
    ]
  }
}
```

支持的场景：`daily` / `weekly`（固定收件人，`mode=fixed`）、`morning` / `overdue` / `due_next` / `focus`（按任务负责人，`mode=assignee`）。

- `mode=fixed` 时必须给出非空 `targets`，否则脚本报错拒绝发送。
- `mode=assignee` 忽略 `targets`，按任务的负责人逐个发送，且每张卡片只包含该负责人自己的任务。
- `focus` 场景固定 @ 任务负责人，读配置只为在面板上可见，改 `targets` 不生效。

| 字段 | 说明 |
|---|---|
| `mode=fixed` | 发给 `targets` 列出的固定收件人 |
| `mode=assignee` | 忽略 `targets`，按任务负责人动态逐个发送 |
| `targets[].type` | `user`=个人私信，`chat`=群 |
| `targets[].id` | 个人 open_id 或群 chat_id |

场景 key：`daily` / `weekly` / `morning` / `overdue` / `due_next`，分别对应日报、周报、开工单、逾期升级、次日提醒。

## plan 计划文件

```yaml
project:
  tasklist: "清单名"
  archive: "归档选项"
  version: "版本选项"
  feature: "功能模块选项"
  progress: "进度选项"
  prd: "PRD 来源（链接或 md 路径）"
  release_start: "2026-01-05"
  release_buffer: "2026-01-12"
  users:
    "负责人名": "ou_xxx"
modules:
  - name: "模块名"
    section: "分组名（可空）"
    owner: ["负责人名"]
    start: "2026-01-05"
    due: "2026-01-08"
    pri: "P0"
    term: "BCP"
    desc: "模块说明"
    tasks:
      - summary: "任务名"
        owner: "负责人名"
        start: "2026-01-05"
        due: "2026-01-07"
        pri: "P0"
        term: "B"
        prd: ["章节面包屑 › 用 › 分隔"]
        desc: "任务说明"
```

要点：

- 模块名每期基本固定，子任务按 PRD 变化。
- 一个任务一个负责人、一个截止日；跨端/跨领域拆成多条。
- `prd` 写章节面包屑，脚本解析成「文档链接#块ID」直达链接；解析不到退回文档首页。
- 负责人必须在 `project.users` 或 `settings.project.users` 里有 open_id，否则跳过指派并提示。

## config/roles.json（一键编排的人员职责表）

`fta run` 的输入之一。姓名 → 职责/领域，open_id 从 `settings.project.users` 读取，不在本文件重复。

```json
{
  "负责人A": {"role": "产品", "lanes": ["产品与验收"]},
  "负责人B": {"role": "后端", "lanes": ["地图后端", "业务后端"]}
}
```

- `role` 只用于兜底推导 `lanes`（产品/UI/设计/后端/前端/算法/测试）；给了 `lanes` 就以 `lanes` 为准。
- `lanes` 决定该人承担的任务领域，一人可多线；`fta run` 按领域把 PRD 章节映射成任务并指派。
- 任何人缺 open_id 直接报错索取，不臆造。模板见 `config/roles.example.json`。

## config/suggestions.json（优化建议投票清单）

`fta vote` 的输入。sid → 建议内容：

```json
{
  "S01": {
    "title": "标题", "desc": "问题与建议（支持飞书 md）",
    "proposer": "ou_发起人", "guid": "关联任务guid",
    "module": "功能模块", "priority": "P1"
  }
}
```

模板见 `config/suggestions.example.json`。

## settings.yaml 的 vote 段

| 路径 | 说明 |
|---|---|
| `vote.chat_id` | 评审群 chat_id，机器人须在群内 |
| `vote.identity` | 发卡片身份 `bot`/`user` |
| `vote.tasklist_guid` | 建议任务所在清单 guid（写进度字段需要） |
| `vote.progress_field` | 过半后写入的进度字段名（如「进度」） |
| `vote.pm_open_id` | 采纳后指派的产品经理 open_id |
| `vote.pools.accept_parent` / `reject_parent` | 采纳/拒绝后任务挂靠的父任务 guid（移出清单，只留 parent） |

投票状态存 `work/votes.db`（SQLite）：`votes` 实名票、`events` 事件幂等、`marks` 一次性流转标记、`sessions` 投票场次（分母快照+截止时间）。`fta vote reset` 可清空重测。
