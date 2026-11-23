---
name: feishu-task-agent
description: 把 PRD / Markdown 需求文档拆解成飞书任务并指派负责人、按版本编排提醒、生成日报周报开工单并推送给指定个人或群的通用智能体。当用户提到「把 PRD 拆成飞书任务」「按文档建迭代任务」「给版本加截止前提醒」「逾期升级」「发日报周报」「早间开工单」「改收件人」「发给某群」时使用。所有项目标识、人员、收件人均来自配置文件，不含任何真实项目或人员信息。
agent_created: true
---

# feishu-task-agent

飞书项目编排智能体。完整行为准则见 [`AGENT.md`](AGENT.md)，配置说明见 [`docs/CONFIG_REFERENCE.md`](docs/CONFIG_REFERENCE.md)。

## 前置检查

```bash
fta doctor
```

确认 `lark-cli` 可用、`config/settings.yaml` 与 `config/recipients.json` 已填写。首次使用先复制 `config/*.example.*` 为正式配置。

## 常用命令

```bash
# 文档 → 计划
fta doc index --source <飞书文档链接或本地 md>
fta doc plan  --source <源> --out work/plan.yaml --dry

# 计划 → 任务（先 dry 后真跑）
fta plan apply --plan work/plan.yaml --dry
fta plan apply --plan work/plan.yaml

# 版本提醒
fta remind setup --version <版本> --minutes 60 --dry
fta remind scan  --version <版本>

# 推送
fta push daily --dry
fta push weekly --dry
fta push morning --dry

# 收件人配置面板
fta panel
```

所有写操作均有 `--dry`，先预演、经使用者确认后再真正执行。

## 关键口径

- 分类互斥优先级：逾期 > 今天到期 > 今天开始。
- 统计只取叶子任务；提前完成 = 完成日早于截止日。
- 周报按完成时间归周，历史完成不混入；逾期遗留、下周到期单列。
- 卡片上限 28KB 安全线，列表可裁剪、统计数字不可裁剪。
- 卡片 Markdown 用粗体代替标题语法。
- 发长中文卡片必须直连 `lark-cli.exe`。

## 详情

- SOP 与人格：[AGENT.md](AGENT.md)
- 快速上手：[docs/QUICKSTART.md](docs/QUICKSTART.md)
- 配置字段：[docs/CONFIG_REFERENCE.md](docs/CONFIG_REFERENCE.md)
- 踩坑与错误码：[docs/PITFALLS.md](docs/PITFALLS.md)
