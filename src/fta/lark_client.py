# -*- coding: utf-8 -*-
"""lark-cli 统一调用层：任务 / 文档 / 通讯录 / 消息 / Base。

所有模块只通过本层访问飞书，避免各自重复拼 subprocess。
依赖本机 lark-cli 已安装并登录。
"""
import datetime
import json
import os
import subprocess
import tempfile
import time

import config

ENV = dict(os.environ, MSYS_NO_PATHCONV="1", PYTHONIOENCODING="utf-8")
_CLI = None


def set_cli(path):
    global _CLI
    _CLI = path or _CLI
    return _CLI


def cli_path():
    if _CLI:
        return _CLI
    s = config.load_settings()
    return (s or {}).get("feishu", {}).get("cli") or "lark-cli"


def _exec(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=ENV)
    except FileNotFoundError:
        return None, "lark-cli 未找到，请检查 config/settings.yaml 的 feishu.cli"
    out = (p.stdout or "") + (p.stderr or "")
    i = out.find("{")
    if i < 0:
        return None, out
    try:
        return json.loads(out[i:]), out
    except Exception:
        return None, out


def cli(args, data=None, params=None, as_identity=None):
    """调业务子命令，例如 cli(['task','tasklists','list'], params={...})。"""
    s = config.load_settings() or {}
    ident = as_identity or s.get("feishu", {}).get("identity") or "user"
    cmd = [cli_path()] + list(args) + ["--as", ident]
    if params is not None:
        cmd += ["--params", json.dumps(params, ensure_ascii=False)]
    if data is not None:
        cmd += ["--data", json.dumps(data, ensure_ascii=False)]
    cmd += ["--format", "json"]
    return _exec(cmd)


def api(method, path, data=None, params=None, as_identity=None):
    """调原始 OpenAPI。path 倾向写完整 /open-apis/...；部分 CLI 版本自动补前缀时请用相对路径。"""
    return cli(["api", method, path], data=data, params=params, as_identity=as_identity)


def ok(d):
    return bool(d and d.get("ok"))


def trim(s, n=200):
    return (s or "").replace("\n", " ")[:n]


def ts(date_str):
    """'2026-01-05' -> 毫秒时间戳字符串（整天）。"""
    return str(int(datetime.datetime.strptime(str(date_str), "%Y-%m-%d").timestamp() * 1000))


def to_date(ms):
    if not ms or str(ms) == "0":
        return None
    try:
        return datetime.datetime.fromtimestamp(int(ms) / 1000).date()
    except (ValueError, OSError, OverflowError):
        return None


# ---------------------------------------------------------------- 清单 / 分组
def find_tasklist(name_or_guid=""):
    s = config.load_settings() or {}
    tl = s.get("feishu", {}).get("tasklist", {})
    wanted = name_or_guid or tl.get("guid") or tl.get("name")
    guid = tl.get("guid") if not name_or_guid else ""
    d, raw = cli(["task", "tasklists", "list"], params={"page_size": 100})
    if not ok(d):
        raise RuntimeError("拉取任务清单失败：" + trim(raw))
    items = (d.get("data") or {}).get("items") or []
    if guid:
        for t in items:
            if t.get("guid") == guid:
                return t["guid"], t.get("name")
    for t in items:
        if wanted and wanted in (t.get("name") or ""):
            return t["guid"], t.get("name")
    raise RuntimeError("找不到清单：%s（现有：%s）" % (wanted, "、".join(x.get("name", "") for x in items)))


def sections(tasklist_guid):
    d, raw = cli(["task", "sections", "list"],
                 params={"resource_type": "tasklist", "resource_id": tasklist_guid, "page_size": 100})
    if not ok(d):
        raise RuntimeError("拉取分组失败：" + trim(raw))
    return {s.get("name"): s["guid"] for s in (d.get("data") or {}).get("items") or []}


def list_tasks(tasklist_guid, limit_pages=20):
    out, token = [], None
    for _ in range(limit_pages):
        p = {"tasklist_guid": tasklist_guid, "page_size": 100}
        if token:
            p["page_token"] = token
        d, _ = cli(["task", "tasklists", "tasks"], params=p)
        if not ok(d):
            break
        data = d.get("data") or {}
        out += data.get("items") or []
        token = data.get("page_token")
        if not data.get("has_more"):
            break
    return out


# ---------------------------------------------------------------- 自定义字段
def custom_fields(tasklist_guid):
    d, raw = cli(["task", "custom_fields", "list"],
                 params={"resource_type": "tasklist", "resource_id": tasklist_guid, "page_size": 100})
    if not ok(d):
        raise RuntimeError("拉取自定义字段失败：" + trim(raw))
    out = {}
    for f in (d.get("data") or {}).get("items") or []:
        setting = f.get("single_select_setting") or f.get("multi_select_setting") or {}
        opts = {o.get("name"): o.get("guid") for o in setting.get("options") or []}
        out[f.get("name")] = {"guid": f.get("guid"), "type": f.get("type"), "options": opts}
    return out



def auth_status():
    """新版 lark-cli 的 auth status 不接受 --as / --format，单独调用。"""
    import subprocess, json
    p = subprocess.run([cli_path(), "auth", "status"], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", env=ENV)
    out = (p.stdout or "") + (p.stderr or "")
    i = out.find("{")
    if i < 0:
        return None, out
    try:
        return json.loads(out[i:]), out
    except Exception:
        return None, out

def field_payload(fields, wanted):
    arr = []
    for name, val in (wanted or {}).items():
        f = fields.get(name)
        if not f or val is None:
            continue
        if f["type"] == "multi_select":
            ids = [f["options"][v] for v in (val if isinstance(val, list) else [val]) if v in f["options"]]
            if ids:
                arr.append({"guid": f["guid"], "type": "multi_select", "multi_select_value": ids})
        else:
            if val in f["options"]:
                arr.append({"guid": f["guid"], "type": "single_select", "single_select_value": f["options"][val]})
    return arr


# ---------------------------------------------------------------- 任务读写
def create(parent=None, **payload):
    if parent:
        d, raw = cli(["task", "subtasks", "create"], data=payload, params={"task_guid": parent})
    else:
        d, raw = cli(["task", "tasks", "create"], data=payload)
    if not ok(d):
        return None, raw
    data = d.get("data") or {}
    t = data.get("task") or data.get("subtask") or {}
    return t.get("guid"), raw


def get(task_guid):
    d, _ = cli(["task", "tasks", "get"], params={"task_guid": task_guid})
    return ((d.get("data") or {}).get("task") if ok(d) else None)


def subtasks(task_guid):
    d, _ = cli(["task", "subtasks", "list"], params={"task_guid": task_guid, "page_size": 100})
    return (d.get("data") or {}).get("items") if ok(d) else []


def patch(task_guid, fields, update_fields):
    d, raw = cli(["task", "tasks", "patch"],
                 data={"task": fields, "update_fields": update_fields},
                 params={"task_guid": task_guid})
    return ok(d), raw


def remove_from_tasklist(task_guid, tasklist_guid):
    d, raw = api("POST", "/open-apis/task/v2/tasks/%s/remove_tasklist" % task_guid,
                 data={"tasklist_guid": tasklist_guid}, as_identity="user")
    return ok(d), raw


# ---------------------------------------------------------------- 人员 / 群 / 消息
def user_names(open_ids):
    open_ids = [x for x in dict.fromkeys(open_ids or []) if x]
    if not open_ids:
        return {}
    d, _ = cli(["contact", "+search-user", "--user-ids", ",".join(open_ids)])
    out = {}
    if ok(d):
        for u in (d.get("data") or {}).get("users") or []:
            out[u.get("open_id")] = u.get("localized_name") or u.get("name") or ""
    return out


def search_user(query):
    d, _ = cli(["contact", "+search-user", "--query", query])
    if ok(d):
        return (d.get("data") or {}).get("users") or []
    return []


def search_chat(query):
    d, _ = cli(["im", "+chat-search", "--query", query])
    if ok(d):
        return (d.get("data") or {}).get("items") or (d.get("data") or {}).get("chats") or []
    return []


def send_message(card, receiver, receive_type="user", as_identity="bot"):
    id_flag = "--chat-id" if receive_type == "chat" else "--user-id"
    cmd = [cli_path(), "im", "+messages-send", "--as", as_identity,
           id_flag, receiver, "--msg-type", "interactive",
           "--content", json.dumps(card, ensure_ascii=False), "--format", "json"]
    return _exec(cmd)


# ---------------------------------------------------------------- 提醒
def set_reminder(task_guid, minutes=60):
    """挂截止前 N 分钟原生提醒（幂等：先清后加）。minutes>0 表示截止前。"""
    d, raw = cli(["task", "+reminder", "--task-id", task_guid, "--set", str(minutes)])
    return ok(d), raw


def clear_reminders(task_guid):
    d, raw = cli(["task", "+reminder", "--task-id", task_guid, "--clear"])
    return ok(d), raw


# ---------------------------------------------------------------- 层级 / 依赖 / 流转
def add_to_tasklist(task_guid, tasklist_guid, section_guid=None):
    """把任务临时加回清单（清单级自定义字段只有在清单内才可写）。"""
    data = {"tasklist_guid": tasklist_guid}
    if section_guid:
        data["section_guid"] = section_guid
    d, raw = api("POST", "/open-apis/task/v2/tasks/%s/add_tasklist" % task_guid, data=data)
    return ok(d), raw


def set_ancestor(task_guid, parent_guid=None):
    """设置父任务；parent_guid 为空表示清空父级。"""
    d, raw = cli(["task", "+set-ancestor", "--task-id", task_guid,
                  "--ancestor-id", parent_guid or ""])
    return ok(d), raw


def comment(task_guid, content):
    d, raw = cli(["task", "+comment", "--task-id", task_guid, "--content", content])
    return ok(d), raw


def complete(task_guid):
    d, raw = cli(["task", "+complete", "--task-id", task_guid])
    return ok(d), raw


def add_dependencies(task_guid, prev_guids):
    """把若干任务设为本任务的前置（飞书自动镜像后置）。"""
    deps = [{"task_guid": g, "type": "prev"} for g in (prev_guids or []) if g]
    if not deps:
        return True, ""
    d, raw = api("POST", "/open-apis/task/v2/tasks/%s/add_dependencies" % task_guid,
                 data={"dependencies": deps})
    return ok(d), raw


def remove_dependencies(task_guid, prev_guids):
    deps = [{"task_guid": g, "type": "prev"} for g in (prev_guids or []) if g]
    if not deps:
        return True, ""
    d, raw = api("POST", "/open-apis/task/v2/tasks/%s/remove_dependencies" % task_guid,
                 data={"dependencies": deps})
    return ok(d), raw


def add_member(task_guid, open_id, role="assignee"):
    d, raw = api("POST", "/open-apis/task/v2/tasks/%s/add_members" % task_guid,
                 data={"members": [{"id": open_id, "role": role, "type": "user"}]})
    return ok(d), raw


def remove_member(task_guid, open_id, role="assignee"):
    d, raw = api("POST", "/open-apis/task/v2/tasks/%s/remove_members" % task_guid,
                 data={"members": [{"id": open_id, "role": role, "type": "user"}]})
    return ok(d), raw


def find_task(summary, tasklist_guid=None):
    """按标题精确/包含匹配找任务：先顶层，再逐层子树。返回第一个命中。"""
    tl = tasklist_guid or find_tasklist()[0]

    def walk(items, depth=0):
        for t in items or []:
            s = (t.get("summary") or "").strip()
            if s == summary or (summary and summary in s):
                return t
            if depth < 4:
                hit = walk(subtasks(t.get("guid")), depth + 1)
                if hit:
                    return hit
        return None

    return walk(list_tasks(tl))


def custom_fields_of(task_guid, tasklist_guid, section_guid=None):
    """读任务自定义字段：子任务摘出清单后 GET 不返回，需临时加回再读再摘出。

    返回 {字段名: 单选值字符串 / 多选值列表}，读不到返回 {}。
    """
    added = False
    if not get(task_guid) or not (get(task_guid) or {}).get("custom_fields"):
        d, _ = add_to_tasklist(task_guid, tasklist_guid, section_guid)
        added = ok(d)
    t = get(task_guid) or {}
    settings = custom_fields(tasklist_guid)
    id2name = {}
    for fname, f in settings.items():
        id2name[f["guid"]] = fname
        for opt_name, opt_guid in (f.get("options") or {}).items():
            id2name[opt_guid] = opt_name
    out = {}
    for x in t.get("custom_fields") or []:
        name = id2name.get(x.get("guid"), x.get("guid"))
        if x.get("single_select_value"):
            out[name] = id2name.get(x["single_select_value"], x["single_select_value"])
        elif x.get("multi_select_value"):
            out[name] = [id2name.get(v, v) for v in x["multi_select_value"]]
    if added:
        remove_from_tasklist(task_guid, tasklist_guid)
    return out


def write_custom_fields(task_guid, tasklist_guid, section_guid, wanted):
    """临时加回清单 → 写字段 → 摘出清单；层级不变、字段值保留。"""
    d, raw = add_to_tasklist(task_guid, tasklist_guid, section_guid)
    if not ok(d):
        return False, raw
    ok_patch, raw = patch(task_guid, {"custom_fields": wanted}, ["custom_fields"])
    remove_from_tasklist(task_guid, tasklist_guid)
    return ok_patch, raw


def sleep(t=0.15):
    time.sleep(t)
