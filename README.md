# feishu-task-agent

> 把 PRD / Markdown 拆解成飞书任务并指派到人，再按版本自动编排提醒、日报与周报的通用智能体。

`feishu-task-agent` 是一个**配置驱动**的飞书项目管理智能体。你只需要维护一份 PRD 和一份计划文件，它就能完成从「需求文档 → 结构化任务 → 负责人排期 → 版本提醒 → 定时推送」的全流程。项目**不包含任何具体公司、项目或人员信息**，所有标识、名称、收件人都在配置文件里声明。

## 它能做什么

| 能力 | 说明 | 命令 |
|---|---|---|
| **PRD / MD 解析** | 读取本地 Markdown 或飞书文档，抽取标题树与锚点，生成可直接引用的章节链接 | `fta doc index` / `fta doc plan` |
| **任务编排** | 按「模块 → 子任务」两级结构批量建任务，自动指派负责人、排起止日期、打自定义字段，并保证子任务不与模块平级 | `fta plan apply` |
| **版本提醒** | 按版本生成三类提醒：截止前原生提醒、逾期 D+N 升级、截止次日温和提醒 | `fta remind setup` / `fta remind scan` |
| **定时推送** | 日报、周报、早间开工单三类卡片，统一分类口径与体积降级（飞书卡片 30KB 上限） | `fta push daily` / `weekly` / `morning` |
| **逾期私信** | D+1 温和提醒、D+3 升级提醒，按「逾期工作日数」阈值命中，逐条私信给任务负责人 | `fta push remind --stage d1` / `d3` |
| **每日聚焦** | 今天到期仍没推进的任务，直接在任务详情页发评论并 @ 负责人，每任务每天只催一次 | `fta push focus` |
| **法定工作日** | 内置 2026/2027 国务院安排，逾期天数按工作日算（跳过周末与节假日、识别调休补班日） | `fta cal` |
| **收件人配置** | 本地网页面板配置每个推送场景发给谁（个人或群），或按任务负责人动态发送 | `fta panel` |
| **一键编排** | 只给人员职责表 + PRD 链接/原文 + 终期，按职责映射模块领域、倒排工作日、生成计划并落库 | `fta run` |
| **建议投票** | 评审卡片群发、实名记票、过半自动采纳/拒绝并流转任务，到期按已投票人数结算 | `fta vote publish/watch/tally/settle` |
| **临时变更** | 临时插需求、改起止日期、取消任务，留审计日志、改期重置提醒 | `fta change add/move/cancel` |

## 设计原则

1. **零硬编码**：清单、Base、字段、人员、版本、收件人全部来自 `config/`，换一个项目只改配置不改代码。
2. **可预演**：所有写操作都有 `--dry` 预览模式，确认无误再真正落库 / 发送。
3. **幂等**：已存在的模块与同名子任务自动跳过；提醒与催办都带状态去重，重跑不会重复打扰。
4. **优雅降级**：卡片体积接近飞书上限时自动裁剪列表，但统计数字始终完整。
5. **口径一致**：统计行的每个数字在正文里必有对应分块；分组严格互斥；逾期一律按工作日。
6. **失败要吵**：收件人配置损坏时直接报错拒绝发送，绝不静默换成另一批人。
7. **跨平台**：仅依赖 Python 3.9+ 标准库与本机 `lark-cli`，无需 pip 安装第三方包。

## 快速开始

```bash
# 1. 复制配置模板并填写你自己的标识
cp config/settings.example.yaml config/settings.yaml
cp config/recipients.example.json config/recipients.json

# 2. 检查环境（lark-cli 是否可用、配置是否完整）
fta doctor

# 3. 从 PRD 生成计划草案（本地 md 或飞书文档链接）
fta doc plan --source examples/sample_prd.md --out work/plan.yaml --dry

# 4. 预演后落库
fta plan apply --plan work/plan.yaml --dry
fta plan apply --plan work/plan.yaml

# 5. 一键编排（只给人员职责 + PRD + 终期 + 版本）
cp config/roles.example.json config/roles.json
fta run --prd <链接或md> --roles config/roles.json --deadline 2026-12-31 --version V2.4.0 --dry
fta plan apply --plan work/plan_generated.json   # 确认后落库

# 6. 生成版本提醒
fta remind setup --version "<你的版本号>" --minutes 60 --dry

# 7. 配置收件人并预览推送
fta panel                       # 浏览器打开 http://127.0.0.1:8765
fta push daily --dry
fta push focus --dry            # 预览今天要催哪些任务
fta push remind --stage d3 --dry

# 8. 优化建议投票（配置 config/suggestions.json + settings.vote）
fta vote publish --sids S01,S02 --hours 24 --dry
fta vote watch                  # 常驻监听，过半自动流转
fta vote tally                  # 查计票

# 9. 临时需求 / 改排期
fta change add --module <模块> --title <需求> --owner <姓名> --start 2026-12-20 --due 2026-12-25 --dry
fta change move --task <标题> --due 2026-12-28 --dry

# 10. 核对法定工作日与逾期天数口径
fta cal 2026-10-01 2026-10-08 --due 2026-09-30 --today 2026-10-08
```

完整字段说明见 [`docs/CONFIG_REFERENCE.md`](docs/CONFIG_REFERENCE.md)，工作流见 [`docs/QUICKSTART.md`](docs/QUICKSTART.md)。

## 目录结构

```
feishu-task-agent/
├── AGENT.md                  # 智能体定义：角色、能力、触发词、SOP
├── SKILL.md                  # WorkBuddy 技能入口（可直接安装为 skill）
├── config/
│   ├── settings.example.yaml # 全局配置模板（全部占位符）
│   ├── recipients.example.json # 收件人配置模板
│   └── plan.example.yaml     # 迭代计划模板
├── src/fta/                  # 核心 Python 包
│   ├── config.py             # 配置加载与校验
│   ├── lark_client.py        # lark-cli 统一调用层
│   ├── prd.py                # PRD / Markdown 解析与锚点索引
│   ├── planner.py            # 计划 → 任务编排（幂等）
│   ├── tasks.py              # 任务树读取与标准化
│   ├── classify.py           # 统一分类口径与统计（日报四类 / 开工单三类 / 周报五块）
│   ├── workcal.py            # 中国法定工作日日历（周末 / 节假日 / 调休补班）
│   ├── calendar_cn.json      # 逐年节假日数据（国务院公布后追加）
│   ├── cards.py              # 卡片构建 + 体积降级
│   ├── notify.py             # 发送层（个人 / 群 / 按负责人 / 严格校验收件人）
│   ├── reminders.py          # 版本提醒 + D+1/D+3 判定与状态去重
│   ├── focus.py              # 每日聚焦：任务评论 @ 负责人（当天去重）
│   ├── sync.py               # Base 同步表写入
│   └── cli.py                # 统一命令行入口
├── orchestrate.py            # [src/fta] 一键编排：职责+PRD+终期 → 计划 + 落库
├── decide.py                 # [src/fta] 优化建议投票：卡片/计票/过半流转/到期结算
├── change.py                 # [src/fta] 临时需求插入 / 改排期 / 取消（审计日志）
├── docs/                     # 使用文档、配置参考、踩坑记录
├── examples/                 # 脱敏示例（PRD / 计划 / 配置）
└── tests/                    # 冒烟测试（含投票/变更纯逻辑）
```

## 依赖

- Python 3.9+
- 本机已安装并登录 `lark-cli`（飞书连接器提供），`lark-cli auth status` 可验证
- 无需第三方 pip 包（内置极简 YAML 解析）

## 许可

MIT
