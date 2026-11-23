# -*- coding: utf-8 -*-
"""极简 YAML 子集解析器（避免依赖 pyyaml）。

支持：嵌套映射、列表（含「列表项里直接写 key」）、`|` / `|-` 多行块、
行内列表 `[a, b]`、引号字符串、# 注释。足够描述任务编排计划。
"""
import re


def _strip_comment(s):
    q = None
    for i, ch in enumerate(s):
        if q:
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
        elif ch == "#" and (i == 0 or s[i - 1] in " \t"):
            return s[:i].rstrip()
    return s.rstrip()


def _scalar(s):
    s = s.strip()
    if not s:
        return None
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [_scalar(x) for x in re.split(r",(?![^\[]*\])", inner)]
    if s.lower() in ("true", "yes"):
        return True
    if s.lower() in ("false", "no"):
        return False
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def load(path):
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    return _parse(_clean(lines))[0]


def loads(text):
    return _parse(_clean(text.splitlines()))[0]


def _clean(lines):
    out = []
    for raw in lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        out.append((_indent(raw), _strip_comment(raw.strip())))
    return out


def _parse(lines, pos=0, indent=0):
    """返回 (value, pos)：解析缩进为 indent 的块。"""
    if pos >= len(lines):
        return None, pos
    cur_indent = lines[pos][0]
    if cur_indent < indent:
        return None, pos
    is_list = lines[pos][1].startswith("- ")
    container = [] if is_list else {}
    while pos < len(lines):
        ind, text = lines[pos]
        if ind < cur_indent:
            break
        if ind > cur_indent:
            break
        if is_list:
            if not text.startswith("- "):
                break
            item = text[2:].strip()
            pos += 1
            if not item:
                val, pos = _parse(lines, pos, _next_indent(lines, pos, cur_indent))
                container.append(val)
            elif ":" in item and not item.startswith(("\"", "'")):
                # 列表项首行直接写 key: value，后续缩进行并入该 dict
                k, v = item.split(":", 1)
                kv = {k.strip(): _scalar(v)}
                sub_indent = _next_indent(lines, pos, cur_indent)
                if sub_indent is not None:
                    more, pos = _parse(lines, pos, sub_indent)
                    if isinstance(more, dict):
                        kv.update(more)
                container.append(kv)
            else:
                container.append(_scalar(item))
        else:
            if ":" not in text:
                pos += 1
                continue
            k, v = text.split(":", 1)
            k, v = k.strip(), v.strip()
            pos += 1
            if v in ("|", "|-", ">", ">-"):
                block, pos = _block(lines, pos, cur_indent, v.endswith("-"))
                container[k] = block
            elif v == "":
                sub_indent = _next_indent(lines, pos, cur_indent)
                if sub_indent is None:
                    container[k] = {}
                else:
                    container[k], pos = _parse(lines, pos, sub_indent)
            else:
                container[k] = _scalar(v)
    return container, pos


def _next_indent(lines, pos, parent_indent):
    if pos >= len(lines):
        return None
    ind = lines[pos][0]
    return ind if ind > parent_indent else None


def _block(lines, pos, parent_indent, strip_last):
    parts = []
    block_indent = None
    while pos < len(lines):
        ind, text = lines[pos]
        if ind <= parent_indent:
            break
        if block_indent is None:
            block_indent = ind
        parts.append(" " * max(0, ind - block_indent) + text)
        pos += 1
    s = "\n".join(parts)
    if strip_last:
        s = s.rstrip("\n")
    return s, pos
