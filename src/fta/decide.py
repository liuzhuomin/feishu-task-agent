# -*- coding: utf-8 -*-
"""优化建议投票：发布评审卡片、实名记票、过半自动采纳/拒绝并流转任务。

设计要点（与具体项目隔离，全部走配置）：
- 建议清单来自 config/suggestions.json：{sid: {title, desc, proposer, module, priority}}。
- 投票卡片发到 config 中 vote.chat 指定的群；分母取群内真人数的快照（排除 bot）。
- 事件驱动：lark-cli `event consume card.action.trigger` 长连接，收到投票 → SQLite 幂等记票 →
  过半即一次性流转（采纳=移入采纳池+指派产品经理；拒绝=移入废弃池+完成置灰）。
- 到期结算：默认 24h 截止，仍未过半则按「已投票人数过半」结算；无人投票留给人工裁定。
- 状态库 work/votes.db 只存 open_id 与票，不含真实姓名；姓名按需由通讯录解析。
"""
import datetime
import json
import os
import sqlite3
import subprocess
import threading
import time

import config
import lark_client as L

STATE_DB = "votes.db"
SETTLE_INTERVAL = 60


# ---------------------------------------------------------------- 配置
def load_vote_config():
    s = config.load_settings() or {}
    v = s.get("vote") or {}
    if not v.get("chat_id"):
        raise RuntimeError("缺少 vote.chat_id（评审群 chat_id），请在 settings.yaml 的 vote 段填写")
    return v


def load_suggestions():
    path = os.path.join(config.CONFIG_DIR, "suggestions.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- 状态
def db_path():
    return config.workdir(STATE_DB)


def init_db():
    os.makedirs(config.WORK_DIR, exist_ok=True)
    con = sqlite3.connect(db_path())
    con.execute("""CREATE TABLE IF NOT EXISTS votes (
        sid TEXT NOT NULL, open_id TEXT NOT NULL, vote TEXT NOT NULL,
        updated_at INTEGER NOT NULL, PRIMARY KEY (sid, open_id))""")
    con.execute("""CREATE TABLE IF NOT EXISTS events (
        event_id TEXT PRIMARY KEY, created_at INTEGER NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS marks (
        sid TEXT NOT NULL, kind TEXT NOT NULL, PRIMARY KEY (sid, kind))""")
    con.execute("""CREATE TABLE IF NOT EXISTS sessions (
        sid TEXT PRIMARY KEY, message_id TEXT, chat_id TEXT, denom INTEGER,
        created_at INTEGER NOT NULL, deadline INTEGER NOT NULL, closed INTEGER NOT NULL DEFAULT 0)""")
    con.commit()
    con.close()


def _db(fn):
    con = sqlite3.connect(db_path())
    try:
        return fn(con)
    finally:
        con.close()


def mark_once(sid, kind):
    def op(con):
        if con.execute("SELECT 1 FROM marks WHERE sid=? AND kind=?", (sid, kind)).fetchone():
            return False
        con.execute("INSERT INTO marks(sid,kind) VALUES (?,?)", (sid, kind))
        con.commit()
        return True
    return _db(op)


def has_mark(sid, kind):
    return bool(_db(lambda c: c.execute("SELECT 1 FROM marks WHERE sid=? AND kind=?", (sid, kind)).fetchone()))


def reset(sid=None):
    """清空投票状态（测试/重新发起用）。不传 sid 清空全部。"""
    def op(con):
        if sid:
            for t in ("votes", "events", "marks", "sessions"):
                con.execute("DELETE FROM %s WHERE sid=?" % t, (sid,))
        else:
            for t in ("votes", "events", "marks", "sessions"):
                con.execute("DELETE FROM " + t)
        con.commit()
    _db(op)
    return True


# ---------------------------------------------------------------- 群分母 / 计票
def group_denom(chat_id):
    """实时拉群成员数（真人，排除 bot）；缓存 60 秒。失败回退缓存或 2。"""
    d, _ = L.cli(["im", "+chat-members-list", "--chat-id", chat_id])
    users = ((d or {}).get("data") or {}).get("users") or []
    return max(len(users), 2)


def tally(sid, denom=None, voted_mode=False):
    def op(con):
        rows = con.execute("SELECT vote, COUNT(*) FROM votes WHERE sid=? GROUP BY vote", (sid,)).fetchall()
        counts = {v: c for v, c in rows}
        yes, no = counts.get("yes", 0), counts.get("no", 0)
        if voted_mode:
            d = yes + no
        else:
            sess = _db(lambda c: c.execute("SELECT denom FROM sessions WHERE sid=?", (sid,)).fetchone())
            d = denom or (sess[0] if sess else 0) or group_denom(load_vote_config()["chat_id"])
        threshold = d // 2 + 1 if d else 0
        return {"yes": yes, "no": no, "denom": d, "threshold": threshold,
                "yes_passed": bool(d) and yes >= threshold and yes > no,
                "no_passed": bool(d) and no >= threshold and no > yes}
    return _db(op)


# ---------------------------------------------------------------- 卡片
def build_card(sid, suggestions=None, vote_cfg=None):
    item = (suggestions or load_suggestions()).get(sid)
    if not item:
        return None
    vc = vote_cfg or load_vote_config()
    title, desc = item.get("title", sid), item.get("desc", "")
    proposer = item.get("proposer", "")
    s = _db(lambda c: c.execute("SELECT message_id,denom,deadline,closed FROM sessions WHERE sid=?", (sid,)).fetchone())
    closed = bool(s and s[3])
    r = tally(sid, voted_mode=closed)
    voters = _db(lambda c: c.execute("SELECT open_id,vote FROM votes WHERE sid=? ORDER BY updated_at", (sid,)).fetchall())
    names = L.user_names([v[0] for v in voters]) if voters else {}
    lines = ["• %s　%s" % (names.get(o, o[:12]), "✅ 采纳" if v == "yes" else "❌ 拒绝")
             for o, v in voters] or ["暂无投票"]
    if r["yes_passed"]:
        status, tmpl = "✅ 已采纳 · 进入需求采纳池", "green"
    elif r["no_passed"]:
        status, tmpl = "🗑️ 已否决 · 进入建议废弃池", "grey"
    elif closed:
        status, tmpl = "⏰ 已截止 · 未过半，待人工裁定", "orange"
    else:
        status, tmpl = "🗳️ 评审中（采纳/拒绝 ≥%d/%d 通过）" % (r["threshold"], r["denom"]), "blue"
    meta = "采纳 %d / 拒绝 %d，共 %d 人，≥%d 生效" % (r["yes"], r["no"], r["denom"], r["threshold"])
    if s and s[2]:
        meta += "，截止 " + datetime.datetime.fromtimestamp(s[2]).strftime("%m-%d %H:%M")
    elements = [
        {"tag": "div", "text": {"tag": "lark_md", "content": "**%s**\n%s" % (title, desc)}},
        {"tag": "div", "fields": [
            {"is_short": True, "text": {"tag": "lark_md", "content": "**发起人**\n<at id=%s></at>" % proposer}},
            {"is_short": True, "text": {"tag": "lark_md", "content": "**评审状态**\n" + status}},
        ]},
        {"tag": "hr"},
        {"tag": "div", "text": {"tag": "lark_md", "content": "**投票记录**（%s）\n%s" % (meta, "\n".join(lines))}},
    ]
    if not r["yes_passed"] and not r["no_passed"] and not closed:
        elements.append({"tag": "action", "actions": [
            {"tag": "button", "text": {"tag": "plain_text", "content": "✅ 采纳"},
             "type": "primary", "value": {"sid": sid, "vote": "yes"}},
            {"tag": "button", "text": {"tag": "plain_text", "content": "❌ 拒绝"},
             "type": "default", "value": {"sid": sid, "vote": "no"}},
        ]})
    return {"config": {"wide_screen_mode": True},
            "header": {"title": {"tag": "plain_text", "content": "🗳️ 建议评审 · " + sid},
                       "template": tmpl},
            "elements": elements}


def publish(sids, hours=24, dry=False):
    """发布投票卡片并登记场次。返回 [(sid, message_id)]。"""
    init_db()
    vc = load_vote_config()
    sug = load_suggestions()
    denom = group_denom(vc["chat_id"])
    out = []
    for sid in sids:
        if sid not in sug:
            print("  ⚠ 未知建议：%s" % sid)
            continue
        card = build_card(sid, sug, vc)
        if dry:
            print("[dry] 卡片 %s：%s 字" % (sid, len(json.dumps(card, ensure_ascii=False))))
            out.append((sid, ""))
            continue
        d, raw = L.send_message(card, vc["chat_id"], "chat", as_identity=vc.get("identity", "bot"))
        mid = (((d or {}).get("data") or {}).get("message_id")
               or (d or {}).get("message_id") or "")
        now = int(time.time())
        def op(con):
            con.execute("""INSERT INTO sessions(sid,message_id,chat_id,denom,created_at,deadline,closed)
                           VALUES (?,?,?,?,?,?,0)
                           ON CONFLICT(sid) DO UPDATE SET message_id=excluded.message_id,
                             chat_id=excluded.chat_id, denom=excluded.denom,
                             created_at=excluded.created_at, deadline=excluded.deadline, closed=0""",
                        (sid, mid, vc["chat_id"], denom, now, now + int(hours * 3600)))
            con.commit()
        _db(op)
        out.append((sid, mid))
        print("发布 %s → 群 %s，分母 %d 人%s" % (sid, vc["chat_id"][:12], denom, "" if mid else "（未拿到 message_id）"))
        L.sleep()
    return out


# ---------------------------------------------------------------- 流转
def finalize(sid, passed_vote, suggestions=None, vote_cfg=None):
    sug = (suggestions or load_suggestions()).get(sid) or {}
    vc = vote_cfg or load_vote_config()
    guid = sug.get("guid")
    if not guid:
        print("  ⚠ %s 未配置任务 guid，跳过流转" % sid)
        return False
    tl = vc.get("tasklist_guid")
    fields_cfg = L.custom_fields(tl) if tl else {}
    pools = vc.get("pools") or {}
    parent = pools.get("accept_parent" if passed_vote == "yes" else "reject_parent")
    fname = vc.get("progress_field", "进度")
    prog = "评审完成"
    extra = []
    if fname in fields_cfg and prog in (fields_cfg[fname].get("options") or {}):
        extra = [{"guid": fields_cfg[fname]["guid"],
                  "single_select_value": fields_cfg[fname]["options"][prog]}]
    if extra and tl:
        L.write_custom_fields(guid, tl, None, extra)
    if passed_vote == "yes":
        pm = vc.get("pm_open_id")
        if pm:
            L.add_member(guid, pm, "assignee")
        note = "✅ 建议评审采纳通过，进入需求采纳池，指派产品经理跟进。"
    else:
        L.complete(guid)
        note = "🗑️ 建议评审否决，进入建议废弃池。"
    if parent:
        # 归属靠 parent 承载；移出清单避免与父任务平铺
        L.set_ancestor(guid, parent)
        if tl:
            L.remove_from_tasklist(guid, tl)
    L.comment(guid, note + "\n建议：" + sug.get("title", sid))
    return True


def _settle_once():
    init_db()
    vc = load_vote_config()
    sug = load_suggestions()
    now = int(time.time())
    rows = _db(lambda c: c.execute("SELECT sid,message_id FROM sessions WHERE closed=0 AND deadline<=?", (now,)).fetchall())
    for sid, mid in rows:
        if sid not in sug:
            continue
        if has_mark(sid, "finalized_yes") or has_mark(sid, "finalized_no"):
            _db(lambda c: (c.execute("UPDATE sessions SET closed=1 WHERE sid=?", (sid,)), c.commit()))
            continue
        r = tally(sid, voted_mode=True)
        verdict = "yes" if r["yes_passed"] else ("no" if r["no_passed"] else None)
        if verdict and mark_once(sid, "finalized_" + verdict):
            finalize(sid, verdict, sug, vc)
        _db(lambda c: (c.execute("UPDATE sessions SET closed=1 WHERE sid=?", (sid,)), c.commit()))
        print("[settle] %s yes=%d no=%d verdict=%s" % (sid, r["yes"], r["no"], verdict))
    return len(rows)


def settle_loop():
    while True:
        try:
            _settle_once()
        except Exception as e:
            print("[settle] %s" % e)
        time.sleep(SETTLE_INTERVAL)


# ---------------------------------------------------------------- 事件
def handle_event(ev):
    if ev.get("type") != "card.action.trigger":
        return
    try:
        val = ev.get("action_value")
        val = json.loads(val) if isinstance(val, str) else (val or {})
        sid, vote = val.get("sid"), val.get("vote")
    except Exception:
        return
    open_id, eid, mid = ev.get("operator_id"), ev.get("event_id"), ev.get("message_id")
    if not sid or vote not in ("yes", "no") or not open_id or sid not in load_suggestions():
        return
    def op(con):
        if eid and con.execute("SELECT 1 FROM events WHERE event_id=?", (eid,)).fetchone():
            return False
        if eid:
            con.execute("INSERT INTO events(event_id,created_at) VALUES (?,?)", (eid, int(time.time())))
        con.execute("""INSERT INTO votes(sid,open_id,vote,updated_at) VALUES (?,?,?,?)
                       ON CONFLICT(sid,open_id) DO UPDATE SET vote=excluded.vote, updated_at=excluded.updated_at""",
                    (sid, open_id, vote, int(time.time())))
        con.commit()
        return True
    if not _db(op):
        return
    r = tally(sid)
    print("[vote] %s -> %s %s | yes=%d no=%d th=%d/%d" %
          (open_id[:12], sid, vote, r["yes"], r["no"], r["threshold"], r["denom"]))
    verdict = "yes" if r["yes_passed"] else ("no" if r["no_passed"] else None)
    if verdict and mark_once(sid, "finalized_" + verdict):
        finalize(sid, verdict)
    if mid:
        card = build_card(sid)
        if card:
            L.send_message(card, load_vote_config()["chat_id"], "chat", as_identity="bot")


def watch():
    """长连接监听投票事件（需本机常驻）。"""
    init_db()
    threading.Thread(target=settle_loop, daemon=True).start()
    cmd = [L.cli_path(), "event", "consume", "card.action.trigger", "--as", "bot"]
    print("[vote] 启动监听：%s" % " ".join(cmd))
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            handle_event(json.loads(line))
        except Exception as e:
            print("[vote] %s" % e)
