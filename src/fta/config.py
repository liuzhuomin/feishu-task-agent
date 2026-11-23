# -*- coding: utf-8 -*-
"""配置加载与校验。所有路径相对项目根目录，可用环境变量覆盖。"""
import json
import os

import miniyaml

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
CONFIG_DIR = os.environ.get("FTA_CONFIG_DIR") or os.path.join(ROOT, "config")
WORK_DIR = os.environ.get("FTA_WORK_DIR") or os.path.join(ROOT, "work")

SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.yaml")
RECIPIENTS_FILE = os.path.join(CONFIG_DIR, "recipients.json")

DEFAULTS = {
    "feishu": {
        "cli": os.environ.get("LARK_CLI", "lark-cli"),
        "identity": "user",
        "self_open_id": "",
        "tasklist": {"name": "", "guid": "", "module_prefixes": ["①", "②", "③", "④", "⑤"]},
        "base": {"token": "", "domain": "", "tables": {}, "views": {}},
        "custom_fields": {
            "archive": "归档", "version": "版本号", "feature": "功能模块",
            "progress": "进度", "priority": "优先级", "term": "终端",
        },
    },
    "project": {"users": {}, "priority": "P0", "term": "BCP"},
    "schedule": {"workdays": [1, 2, 3, 4, 5], "morning": "09:00", "evening": "18:30"},
    "cards": {"max_bytes": 28672, "per_group_limit": 10, "total_lines_limit": 40},
}


def _merge(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_settings(path=None):
    path = path or SETTINGS_FILE
    if not os.path.exists(path):
        return None
    data = miniyaml.load(path) or {}
    return _merge(DEFAULTS, data)


def load_recipients(path=None):
    path = path or RECIPIENTS_FILE
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def workdir(*parts):
    os.makedirs(WORK_DIR, exist_ok=True)
    return os.path.join(WORK_DIR, *parts)


def is_placeholder(value):
    """粗判是否为未填写的占位符。"""
    if not isinstance(value, str):
        return False
    v = value.strip()
    return (not v or v.startswith(("ou_", "oc_")) and "ID" in v
            or "_HERE" in v or "_NAME" in v or v.startswith("/path/to/")
            or v in ("MY_TASKLIST_NAME", "BASE_TOKEN_HERE"))
