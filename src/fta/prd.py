# -*- coding: utf-8 -*-
"""需求文档解析：支持本地 Markdown 与飞书文档，抽取章节树与锚点。"""
import json
import os
import re

import config
import lark_client as L

HEAD = {3: 1, 4: 2, 5: 3, 6: 4, 7: 5, 8: 6, 9: 7, 10: 8, 11: 9}


def doc_id(url_or_id):
    m = re.search(r"/(?:docx|docs)/([A-Za-z0-9]+)", url_or_id or "")
    return m.group(1) if m else url_or_id


def _block_text(b):
    for v in b.values():
        if isinstance(v, dict) and "elements" in v:
            s = "".join(e.get("text_run", {}).get("content", "") for e in v["elements"])
            if s.strip():
                return s.strip()
    return ""


def _fetch_doc_blocks(doc):
    items, token = [], None
    for _ in range(40):
        p = {"page_size": 500, "document_revision_id": -1}
        if token:
            p["page_token"] = token
        d, raw = L.api("GET", "/open-apis/docx/v1/documents/%s/blocks" % doc, params=p)
        if not L.ok(d):
            raise RuntimeError("拉取文档块失败：" + L.trim(raw, 400))
        data = d.get("data") or {}
        items += data.get("items") or []
        token = data.get("page_token")
        if not data.get("has_more"):
            break
    return items


def _tree_from_headings(headings):
    """headings: [(level, text, url)] -> 带面包屑的索引条目。"""
    stack, out = [], []
    for level, text, url in headings:
        if not text:
            continue
        while stack and stack[-1]["level"] >= level:
            stack.pop()
        stack.append({"level": level, "text": text})
        out.append({
            "level": level, "text": text,
            "crumb": " › ".join(s["text"] for s in stack),
            "url": url,
        })
    return out


def index_from_doc(url):
    doc = doc_id(url)
    base = url.split("#")[0]
    blocks = _fetch_doc_blocks(doc)
    hs = []
    for b in blocks:
        lvl = HEAD.get(b.get("block_type"))
        if not lvl:
            continue
        text = _block_text(b)
        if text:
            hs.append((lvl, text, "%s#%s" % (base, b["block_id"])))
    return {"source": url, "doc": base, "doc_id": doc,
            "blocks": len(blocks), "headings": _tree_from_headings(hs)}


def index_from_markdown(path):
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    hs = []
    for i, line in enumerate(lines, 1):
        m = re.match(r"^(#{1,6})\s+(.*)$", line.strip())
        if m:
            hs.append((len(m.group(1)), m.group(2).strip(), "%s#L%d" % (os.path.basename(path), i)))
    return {"source": path, "doc": path, "doc_id": "local",
            "blocks": len(lines), "headings": _tree_from_headings(hs)}


def build_index(source):
    if os.path.exists(source) or source.endswith(".md"):
        return index_from_markdown(source)
    return index_from_doc(source)


def save_index(idx, path=None):
    path = path or config.workdir("prd_index.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=1)
    return path


def load_index(path=None):
    path = path or config.workdir("prd_index.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _norm(s):
    return re.sub(r"\s+", "", s or "").replace("〉", "›")


def resolve(index, query):
    """把面包屑字符串解析为索引条目；支持只给末段、包含匹配。"""
    if not index or not query:
        return None
    parts = [_norm(p) for p in re.split(r"[›>/]", query) if p.strip()]
    if not parts:
        return None
    cands = []
    for h in index.get("headings", []):
        crumb = [_norm(x) for x in h["crumb"].split("›")]
        if crumb[-1] == parts[-1]:
            if len(parts) == 1:
                cands.append((0, h))
                continue
            anc, j = crumb[:-1], 0
            for seg in parts[:-1]:
                while j < len(anc) and anc[j] != seg:
                    j += 1
                if j == len(anc):
                    break
                j += 1
            else:
                cands.append((len(crumb) - len(parts), h))
    if not cands:
        tail = parts[-1]
        for h in index.get("headings", []):
            crumb = [_norm(x) for x in h["crumb"].split("›")]
            if tail in crumb[-1]:
                cands.append((0, h))
    if not cands:
        return None
    cands.sort(key=lambda x: (x[0], len(x[1]["crumb"])))
    return cands[0][1]


def draft_plan(index, project_meta=None, max_tasks_per_module=8):
    """从章节树生成计划草案：二级标题作模块，其下三级标题作任务。"""
    project_meta = project_meta or {}
    modules = []
    for h in index.get("headings", []):
        if h["level"] != 2:
            continue
        modules.append({
            "name": h["text"], "section": "",
            "owner": ["OWNER_A"], "start": project_meta.get("release_start", ""),
            "due": project_meta.get("release_buffer", ""),
            "pri": "P0", "term": "BCP", "desc": "",
            "_crumb": h["crumb"], "tasks": [],
        })
    # 把三级标题挂到最近的二级模块下
    cur = None
    for h in index.get("headings", []):
        if h["level"] == 2:
            cur = next((m for m in modules if m["name"] == h["text"]), None)
        elif h["level"] == 3 and cur and len(cur["tasks"]) < max_tasks_per_module:
            cur["tasks"].append({
                "summary": h["text"], "owner": "OWNER_A",
                "start": project_meta.get("release_start", ""),
                "due": project_meta.get("release_buffer", ""),
                "pri": "P0", "term": "BCP", "prd": [h["crumb"]], "desc": "",
            })
    modules = [m for m in modules if m["tasks"]]
    for m in modules:
        m.pop("_crumb", None)
    plan = {
        "project": {
            "tasklist": project_meta.get("tasklist", ""),
            "archive": project_meta.get("archive", ""),
            "version": project_meta.get("version", ""),
            "feature": project_meta.get("feature", ""),
            "progress": project_meta.get("progress", ""),
            "prd": index.get("source", ""),
            "release_start": project_meta.get("release_start", ""),
            "release_buffer": project_meta.get("release_buffer", ""),
            "title": project_meta.get("title", "示例迭代任务清单"),
        },
        "modules": modules,
    }
    return plan
