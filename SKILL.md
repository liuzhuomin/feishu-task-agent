---
name: feishu-task-agent
description: 把 PRD / Markdown 需求文档拆解成飞书任务并指派负责人、按版本编排提醒、生成日报周报开工单并推送给指定个人或群的通用智能体。还支持一键编排（只给人员职责+PRD+终期）、优化建议投票的采纳/拒绝自动流转、临时需求插入与改排期。当用户提到「把 PRD 拆成飞书任务」「按文档建迭代任务」「给版本加截止前提醒」「逾期升级」「发日报周报」「早间开工单」「任务评论催办」「改收件人」「发给某群」「逾期天数怎么算」「按 PRD 和职责排一期」「发起建议投票」「采纳/拒绝建议」「临时插需求」「改排期」时使用。内置中国法定工作日日历（周末/节假日/调休补班），逾期天数按工作日计。所有项目标识、人员、收件人均来自配置文件，不含任何真实项目或人员信息。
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

# 逾期私信（D+1 / D+3，按工作日阈值命中，逐条发给负责人）
fta push remind --stage d1 --dry
fta push remind --stage d3 --dry

# 每日聚焦（今天到期未完成的任务，在任务详情页评论并 @ 负责人）
fta push focus --dry

# 核对法定工作日与逾期天数口径
fta cal 2026-10-01 2026-10-08 --due 2026-09-30 --today 2026-10-08

# 一键编排：只给人员职责 + PRD + 终期 + 版本
fta run --prd <链接或md> --roles config/roles.json --deadline 2026-12-31 --version V2.4.0 --dry

# 优化建议投票：发布 → 监听 → 计票 → 结算
fta vote publish --sids S01,S02 --hours 24 --dry
fta vote watch
fta vote tally
fta vote settle

# 临时需求 / 改排期 / 取消
fta change add --module <模块> --title <需求> --owner <姓名> --start 2026-12-20 --due 2026-12-25 --dry
fta change move --task <标题> --due 2026-12-28 --dry
fta change cancel --task <标题> --reason "需求撤销"

# 收件人配置面板
fta panel
```

`--force` 可在非工作日强制补发；不加时脚本会自动跳过周末与法定节假日。

所有写操作均有 `--dry`，先预演、经使用者确认后再真正执行。

## 关键口径

- **逾期天数一律按工作日**：`workcal.overdue_workdays(due, today)`，跳过周末与法定节假日，识别调休补班日。绝不用自然日差 —— 周五到期、周一查看是 1 个工作日，不是 3 天。
- 分类严格互斥：日报 `完成 > 逾期 > 今天到期 > 今天开始`；开工单 `逾期 > 今天到期 > 今天开始`（无提前完成块）。
- **统计行的每个数字在正文必有对应分块**，分组条数直接等于统计数字。
- 周报五块：总体进度 / 本周统计 / 逾期遗留 / 本周完成 / 本周未完成 / 下周到期；周区间含周末（`[本周一, 下周一)`），否则周六日到期的任务会静默消失。
- 周报触发看「本周最后一个会跑的工作日」，不看星期五：周五放假自动提前到周四或周三。
- D+1/D+3 用阈值 + 状态去重（`k>=1` / `k>=3`），不用「恰好第 N 天」，否则长假后永久漏发。
- 催办与提醒只走任务 API，不读多维表格快照。
- 收件人配置异常（缺失 / mode 不对 / targets 为空）直接报错拒绝发送，不静默 fallback。
- 按负责人分发时必须裁剪任务集，每人只看自己的任务。
- 卡片上限 28KB 安全线，列表可裁剪、统计数字不可裁剪。
- 卡片 Markdown 用粗体代替标题语法。
- 发长中文卡片必须直连 `lark-cli.exe`。
- 一键编排缺人员 open_id 直接报错索取，绝不臆造；`--dry` 先出草案。
- 投票过半只流转一次（幂等标记），重复点票不会重复发通知；到期按已投票人数过半结算。
- 子任务写自定义字段走「临时进清单 → patch → 移出清单」，写后移出保持层级；改期会重置逾期提醒状态。

## 详情

- SOP 与人格：[AGENT.md](AGENT.md)
- 快速上手：[docs/QUICKSTART.md](docs/QUICKSTART.md)
- 配置字段：[docs/CONFIG_REFERENCE.md](docs/CONFIG_REFERENCE.md)
- 踩坑与错误码：[docs/PITFALLS.md](docs/PITFALLS.md)
