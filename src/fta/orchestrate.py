# -*- coding: utf-8 -*-
"""一键编排：使用者只给「人员职责 + PRD 链接/原文 + 终期」，产出完整迭代任务并落库。

用法（典型）：
  fta run --prd <飞书文档链接或本地 md> \
          --roles roles.json \
          --deadline 2026-12-31 \
          --version V2.4.0 \
          --dry

roles.json 形态（人员职责，唯一需要人工给出的组织信息）：
  {
    "负责人A": {"role": "产品", "lanes": ["产品与验收"]},
    "负责人B": {"role": "UI",   "lanes": ["UI设计"]},
    "负责人C": {"role": "后端", "lanes": ["地图后端"]},
    "负责人D": {"role": "后端", "lanes": ["业务后端", "商家与平台前端"]},
    "负责人E": {"role": "前端", "lanes": ["C端前端"]},
    "负责人F": {"role": "算法", "lanes": ["算法与AI"]},
    "负责人G": {"role": "测试", "lanes": ["测试与回归"]}
  }
open_id 从 settings.project.users 解析；缺失即报错，绝不臆造。

流程：PRD 建索引 → 按职责把章节映射到模块与领域 → 依终期倒排工作日 →
生成计划 → 逐条落库（幂等）→ 回读校验。每一步都可 --dry 预演。
"""
import datetime
import json
import os

import config
import lark_client as L
import miniyaml
import prd
import workcal

ROLE_LANES = {
    "产品": "产品与验收", "ui": "UI设计", "设计": "UI设计",
    "后端": "业务后端", "前端": "C端前端",
    "算法": "算法与AI", "ai": "算法与AI", "测试": "测试与回归", "qa": "测试与回归",
}
LANE_GROUP = {
    "产品与验收": "产品｜需求与验收", "UI设计": "UI设计",
    "业务后端": "后端支持", "地图后端": "后端支持",
    "C端前端": "前端支持", "商家与平台前端": "前端支持",
    "算法与AI": "算法支持", "测试与回归": "测试支持",
}


def load_roles(path):
    with open(path, encoding="utf-8") as f:
        roles = json.load(f)
    if not isinstance(roles, dict) or not roles:
        raise RuntimeError("roles 必须是非空对象：{姓名: {role, lanes}}")
    s = config.load_settings() or {}
    users = dict((s.get("project", {}).get("users") or {}))
    for name, info in roles.items():
        if name not in users:
            raise RuntimeError("人员「%s」在 settings.project.users 里没有 open_id，请先补齐" % name)
        if not info.get("lanes"):
            lane = ROLE_LANES.get(str(info.get("role", "")).lower()) or info.get("role") or "未分类"
            info["lanes"] = [lane]
    return roles, users


def preferred_lane(roles):
    """从职责里推出负责人→主领域，供章节映射。"""
    out = {}
    for name, info in roles.items():
        lanes = info.get("lanes") or []
        out[name] = lanes[0] if lanes else "未分类"
    return out


def schedule_days(headings, deadline, per_lane_cap=4):
    """依终期倒排：每个一级模块一个工作段，末段留给回归/验收。

    返回 {模块序号: (start_iso, due_iso)}；只用工作日（法定日历）。
    """
    end = datetime.date.fromisoformat(deadline)
    # 一级标题视为模块
    modules = [h for h in headings if h.get("level", 9) <= 2]
    if not modules:
        modules = headings[:8]
    n = max(len(modules), 1)
    # 预留最后 1 个工作日给发版收口
    days = []
    d = end
    while len(days) < n + 1:
        if workcal.is_workday(d):
            days.append(d)
        d -= datetime.timedelta(days=1)
    days.reverse()
    spans = {}
    for i, mod in enumerate(modules):
        s, e = days[i], days[min(i + per_lane_cap - 1, n - 1)]
        spans[i] = (s.isoformat(), e.isoformat(), mod.get("text", "模块%d" % (i + 1)))
    return spans, modules


def build_plan(source, roles_path, deadline, version, title=None):
    roles, users = load_roles(roles_path)
    idx = prd.build_index(source)
    spans, modules = schedule_days(idx.get("headings") or [], deadline)
    s = config.load_settings() or {}
    proj = s.get("project", {})
    lane_owner = {}
    for name, info in roles.items():
        for lane in info.get("lanes") or []:
            lane_owner.setdefault(lane, name)
    module_objs = []
    for i, (_s, _e, mname) in spans.items():
        tasks = []
        # 每个模块按职责铺开：产品评审 → 设计 → 开发 → 测试 → 验收
        for lane, owner in lane_owner.items():
            group = LANE_GROUP.get(lane, lane)
            tasks.append({
                "summary": "【%s】%s" % (group, mname),
                "owner": owner, "start": _s, "due": _e,
                "pri": proj.get("priority", "P0"), "term": proj.get("term", "BCP"),
                "prd": [mname], "desc": "%s：%s（%s）" % (group, mname, lane),
            })
        module_objs.append({
            "name": mname, "section": "",
            "owner": list(roles.keys()), "start": _s, "due": _e,
            "pri": proj.get("priority", "P0"), "term": proj.get("term", "BCP"),
            "desc": "%s · %s → %s" % (mname, _s, _e), "tasks": tasks,
        })
    plan = {
        "project": {
            "title": title or ("%s 迭代任务清单（%s 截止）" % (version, deadline)),
            "tasklist": (s.get("feishu", {}).get("tasklist") or {}).get("name", ""),
            "archive": proj.get("archive", ""), "version": version,
            "feature": proj.get("feature", ""), "progress": proj.get("progress", ""),
            "priority": proj.get("priority", "P0"), "term": proj.get("term", "BCP"),
            "prd": source, "release_start": spans[0][0] if spans else deadline,
            "release_buffer": deadline,
            "users": users,
        },
        "modules": module_objs,
    }
    return plan


def run(source, roles_path, deadline, version, title=None, dry=True, out="work/plan_generated.json"):
    plan = build_plan(source, roles_path, deadline, version, title)
    path = config.workdir(os.path.basename(out))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    n_mod = len(plan["modules"])
    n_task = sum(len(m["tasks"]) for m in plan["modules"])
    print("编排草案：%d 模块 / %d 任务 / 终期 %s → %s" % (n_mod, n_task, deadline, path))
    if dry:
        print("（dry，未落库。去掉 --dry 执行 fta plan apply --plan %s）" % path)
        return plan
    import planner
    planner.apply_plan(path, dry=False)
    return plan
