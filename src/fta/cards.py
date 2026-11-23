# -*- coding: utf-8 -*-
"""飞书交互卡片构建。统一配色、分组渲染、按钮与体积自检。"""
import config

_TEMPLATES = {"red": "red", "blue": "blue", "orange": "orange",
              "green": "green", "grey": "grey", "turquoise": "turquoise"}


def card(title, subtitle, template, md_lines, buttons=None):
    """buttons: [(文本, url, primary_bool), ...]"""
    elements = [{"tag": "markdown", "content": "\n".join(md_lines)}]
    if buttons:
        cols = []
        for text, url, primary in buttons:
            cols.append({"tag": "column", "width": "auto", "elements": [{
                "tag": "button", "text": {"tag": "plain_text", "content": text},
                "type": "primary" if primary else "default",
                "behaviors": [{"tag": "open_url", "default_url": url}],
            }]})
        elements.append({"tag": "column_set", "flex_mode": "none", "columns": cols})
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": title},
            "subtitle": {"tag": "plain_text", "content": subtitle or ""},
            "template": _TEMPLATES.get(template, template),
        },
        "body": {"elements": elements},
    }


def render_groups(trimmed, hidden, titles):
    """把分类组渲染成 markdown 行，组间空一行；超限组显示「另有 N 项」。"""
    md = []
    for k, rows in trimmed:
        if not rows:
            continue
        md.append("**%s（%d）**" % (titles.get(k, k), len(rows) + hidden.get(k, 0)))
        md += ["- " + r for r in rows]
        if hidden.get(k, 0):
            md.append("> 另有 %d 项未展示" % hidden[k])
        md.append("")
    return md


def assert_size(card_obj):
    import classify
    n = classify.card_bytes(card_obj)
    s = config.load_settings() or {}
    cap = int(s.get("cards", {}).get("max_bytes", 28672))
    if n > cap:
        raise RuntimeError("卡片体积 %dB 超过安全线 %dB，请调低每类限量" % (n, cap))
    return n


def note(text):
    return "<font color='grey'>%s</font>" % text
