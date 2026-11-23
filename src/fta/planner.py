# -*- coding: utf-8 -*-
"""计划编排：把 plan 里的模块/子任务幂等写入飞书清单。"""
import json
import os

import config
import lark_client as L
import miniyaml
import prd


def load_plan(path):
    if str(path).endswith(".json"):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return miniyaml.load(path)


def save_plan(plan, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if str(path).endswith(".json"):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
    else:
        # 用 JSON 落盘保证可逆读（YAML 写出非本模块职责）
        with open(path + ".json", "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
    return path


def _users(plan, settings):
    out = dict((settings.get("project", {}).get("users") or {}))
    out.update((plan.get("project", {}).get("users") or {}))
    return out


def _members(names, users):
    out = []
    for n in names or []:
        if n in users:
            out.append({"id": users[n], "role": "assignee", "type": "user"})
        else:
            print("  ⚠ 缺少负责人 %s 的 open_id，跳过指派" % n)
    return out


def _desc(task, project, index):
    parts = []
    meta = []
    if task.get("pri"):
        meta.append("优先级 " + str(task["pri"]))
    if task.get("term"):
        meta.append("终端 " + str(task["term"]))
    if project.get("progress"):
        meta.append("进度 " + str(project["progress"]))
    if meta:
        parts.append("｜".join(meta))
    qs = task.get("prd") or []
    if isinstance(qs, str):
        qs = [qs]
    if qs and index:
        head = ["PRD 原文（点击直达）："]
        for q in qs:
            hit = prd.resolve(index, q)
            head.append("· %s\n  %s" % ((hit["crumb"], hit["url"]) if hit else (q, index.get("doc", ""))))
        parts.append("\n".join(head))
    if (task.get("desc") or "").strip():
        parts.append(task["desc"].strip())
    return "\n\n".join(parts)


def _fields(project, module, fields):
    cf = config.load_settings().get("feishu", {}).get("custom_fields", {})
    wanted = {
        cf.get("archive", "归档"): project.get("archive"),
        cf.get("version", "版本号"): project.get("version"),
        cf.get("feature", "功能模块"): project.get("feature"),
        cf.get("progress", "进度"): project.get("progress"),
        cf.get("priority", "优先级"): (module or {}).get("pri") or project.get("priority"),
        cf.get("term", "终端"): (module or {}).get("term") or project.get("term"),
    }
    return L.field_payload(fields, wanted)


def apply_plan(plan_path, dry=False, only=""):
    settings = config.load_settings() or {}
    plan = load_plan(plan_path)
    project = plan.get("project") or {}
    tl_guid, tl_name = L.find_tasklist(project.get("tasklist", ""))
    users = _users(plan, settings)
    fields = L.custom_fields(tl_guid)
    secs = L.sections(tl_guid)

    index = None
    prd_src = project.get("prd") or settings.get("project", {}).get("prd")
    if prd_src:
        try:
            index = prd.load_index()
            if index.get("source") != prd_src:
                index = None
        except Exception:
            index = None
        if index is None:
            index = prd.build_index(prd_src)
            prd.save_index(index)

    tops = [t for t in L.list_tasks(tl_guid) if not t.get("parent_task_guid")]
    made = skipped = 0
    print("清单：%s ｜ 版本：%s" % (tl_name, project.get("version", "")))
    for mod in plan.get("modules") or []:
        name = mod.get("name")
        if only and only not in name:
            continue
        found = next((t for t in tops if t.get("summary") == name), None)
        parent = found["guid"] if found else None
        if parent:
            print("\n[模块] %s 已存在，复用" % name)
        elif dry:
            print("\n[模块] %s → 将新建" % name)
            parent = "DRY-" + name
        else:
            payload = {
                "summary": name, "description": mod.get("desc") or "",
                "start": {"is_all_day": True, "timestamp": L.ts(mod["start"])},
                "due": {"is_all_day": True, "timestamp": L.ts(mod["due"])},
                "members": _members(mod.get("owner"), users),
                "tasklists": [{"tasklist_guid": tl_guid}],
            }
            sec = secs.get(mod.get("section") or "")
            if sec:
                payload["tasklists"][0]["section_guid"] = sec
            cf = _fields(project, mod, fields)
            if cf:
                payload["custom_fields"] = cf
            parent, raw = L.create(**payload)
            if not parent:
                print("  ✗ 模块创建失败：" + L.trim(raw, 300))
                continue
            print("\n[模块] %s 新建" % name)

        olds = {} if str(parent).startswith("DRY-") else {x.get("summary"): x for x in L.subtasks(parent)}
        for task in mod.get("tasks") or []:
            s = task.get("summary")
            if s in olds:
                skipped += 1
                print("  = 已存在：%s" % s)
                continue
            if dry:
                print("  + %s ｜ %s~%s ｜ %s" % (s, task.get("start"), task.get("due"), task.get("owner")))
                continue
            payload = {
                "summary": s, "description": _desc(task, project, index),
                "start": {"is_all_day": True, "timestamp": L.ts(task["start"])},
                "due": {"is_all_day": True, "timestamp": L.ts(task["due"])},
                "members": _members([task["owner"]] if task.get("owner") else [], users),
            }
            g, raw = L.create(parent=parent, **payload)
            if not g:
                print("  ✗ 失败：%s %s" % (s, L.trim(raw, 200)))
                continue
            t = L.get(g) or {}
            if t.get("tasklists"):
                L.remove_from_tasklist(g, tl_guid)
            made += 1
            print("  + %s" % s)
            L.sleep()
    print("\n计划子任务：新建 %d，跳过 %d%s" % (made, skipped, "（dry）" if dry else ""))
    return {"made": made, "skipped": skipped}
