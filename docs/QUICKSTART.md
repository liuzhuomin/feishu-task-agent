# 快速上手

## 1. 准备环境

- Python 3.9+
- 本机安装并登录 `lark-cli`：执行 `lark-cli auth status` 确认可用
- 在飞书中准备好：一个任务清单、需要的自定义字段选项、成员 open_id

## 2. 初始化配置

```bash
cp config/settings.example.yaml config/settings.yaml
cp config/recipients.example.json config/recipients.json
```

编辑 `config/settings.yaml`，至少填写：

- `feishu.cli`：lark-cli 可执行文件路径（Windows 用 `.exe`）
- `feishu.tasklist.name` 或 `guid`：你的任务清单
- `feishu.tasklist.module_prefixes`：版本模块的标题前缀
- `project.users`：负责人姓名 → open_id 映射
- `feishu.self_open_id`：自测收件人

编辑 `config/recipients.json`，设置每个推送场景的收件人（也可以稍后用网页面板配置）。

然后检查：

```bash
fta doctor
```

## 3. 从文档生成任务

本地 Markdown：

```bash
fta doc index --source examples/sample_prd.md
fta doc plan --source examples/sample_prd.md --out work/plan.yaml --dry
```

飞书文档：

```bash
fta doc index --source "https://你的域名.feishu.cn/docx/文档ID" --find "需求概述"
fta doc plan --source "https://你的域名.feishu.cn/docx/文档ID" --out work/plan.yaml --dry
```

生成的 `work/plan.yaml.json` 是草案：检查模块、任务、负责人、日期，按需修改。

## 4. 落库到飞书

```bash
fta plan apply --plan work/plan.yaml.json --dry    # 预演
fta plan apply --plan work/plan.yaml.json          # 真跑
```

脚本会：复用同名模块 → 建子任务 → 指派负责人 → 排期 → 打字段 → 拼 PRD 锚点链接 → 把子任务从清单层摘掉（保持层级）。同名子任务自动跳过，可重复执行。

## 5. 配置版本提醒

```bash
fta remind setup --version "你的版本" --minutes 60 --dry   # 预览将挂提醒的任务
fta remind setup --version "你的版本" --minutes 60         # 挂载截止前 1 小时提醒
fta remind scan --version "你的版本" --days 1 3            # 扫次日 / D+3 未完成
```

提醒是飞书原生能力，到点由飞书服务器推送，不依赖本工具常驻。

## 6. 推送日报 / 周报 / 开工单

```bash
fta push daily --dry      # 预览卡片正文
fta push weekly --dry
fta push morning --dry

fta push daily            # 按配置发送
fta push weekly --to-me   # 只发给自测人（先验证效果）
```

非工作日默认不推送（`--dry` 预览不受限制）。

## 7. 收件人配置面板

```bash
fta panel
# 浏览器打开 http://127.0.0.1:8765
```

面板可切换每个场景的「固定收件人 / 按负责人」，添加个人或群，保存后写回 `config/recipients.json`，脚本下次运行自动读取。面板还提供测试卡片按钮（发给自测人）。

> 注意：机器人给群发消息，必须先把机器人加进该群；机器人给个人发私信，需应用的可用范围覆盖该成员。这两项是飞书侧配置，与本工具无关。

## 建议的定时任务（WorkBuddy / cron）

| 场景 | 时间 | 命令 |
|---|---|---|
| 早间开工单 | 工作日 09:00 | `fta push morning` |
| 逾期升级 | 工作日 09:00 | `fta remind scan --days 3` 后推送 |
| 日报 | 工作日 18:30 | `fta push daily` |
| 周报 | 周五 18:30 | `fta push weekly` |

推送严格卡在工作日 09:00–18:30，周末与非工作时段不打扰。
