# -*- coding: utf-8 -*-
"""零依赖收件人配置面板（http.server）。可配置每个推送场景发给谁。"""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

import config

HTML = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>推送收件人配置</title><style>
body{font-family:system-ui,-apple-system,sans-serif;max-width:900px;margin:32px auto;padding:0 16px;color:#222}
h1{font-size:20px} .scene{border:1px solid #e3e3e3;border-radius:8px;padding:14px;margin:12px 0}
.scene h2{font-size:15px;margin:0 0 8px} .meta{color:#888;font-size:12px}
.row label{margin-right:16px;font-size:13px} button{padding:6px 14px;cursor:pointer}
input,select{padding:4px 8px;margin:2px 6px 2px 0} .tag{display:inline-block;background:#eef;padding:2px 8px;border-radius:10px;margin:2px;font-size:12px}
pre{background:#f6f6f6;padding:10px;overflow:auto;font-size:12px}
</style></head><body>
<h1>推送收件人配置</h1>
<p class="meta">配置各定时任务发给谁。fixed=固定收件人；assignee=按任务负责人。保存后脚本自动读取。</p>
<div id="app">加载中…</div>
<script>
const API='';
async function load(){const cfg=await (await fetch(API+'/api/config')).json();
 let h='';for(const [k,v] of Object.entries(cfg)){if(k.startsWith('_'))continue;
  h+=`<div class="scene"><h2>${v.name||k} <span class="meta">${v.schedule||''}</span></h2>`;
  h+=`<div class="row">模式：<select id="m_${k}" onchange="render('${k}')">
   <option value="fixed" ${v.mode==='fixed'?'selected':''}>固定收件人</option>
   <option value="assignee" ${v.mode==='assignee'?'selected':''}>按负责人</option></select></div>`;
  h+=`<div id="t_${k}"></div><div class="row"><button onclick="save('${k}')">保存</button> <button onclick="test('${k}')">发测试卡片</button></div></div>`;}
 document.getElementById('app').innerHTML=h;
 for(const k of Object.keys(cfg)){if(k.startsWith('_'))continue;render(k);}
 window._cfg=cfg;}
function targets(k){return (window._cfg[k]&&window._cfg[k].targets)||[];}
function render(k){const mode=document.getElementById('m_'+k).value;
 const box=document.getElementById('t_'+k);
 if(mode==='assignee'){box.innerHTML='<p class="meta">按每条任务的负责人动态发送，无需指定收件人。</p>';return;}
 let h='<div class="meta">收件人：</div>';
 targets(k).forEach((t,i)=>{h+=`<span class="tag">${t.type==='chat'?'群':'人'} · ${t.name||t.id}
  <a href="javascript:del('${k}',${i})">×</a></span>`;});
 h+=`<div class="row"><select id="ty_${k}"><option value="user">个人</option><option value="chat">群</option></select>
  <input id="id_${k}" placeholder="open_id / chat_id"><input id="nm_${k}" placeholder="名称">
  <button onclick="add('${k}')">添加</button></div>`;
 box.innerHTML=h;}
function add(k){const ty=document.getElementById('ty_'+k).value,id=document.getElementById('id_'+k).value.trim(),nm=document.getElementById('nm_'+k).value.trim();
 if(!id)return;window._cfg[k].targets.push({type:ty,id,name:nm||id});render(k);}
function del(k,i){window._cfg[k].targets.splice(i,1);render(k);}
async function save(k){const body={};for(const s of Object.keys(window._cfg)){if(s.startsWith('_'))continue;
  body[s]={mode:document.getElementById('m_'+s).value,targets:window._cfg[s].targets||[],
   name:window._cfg[s].name,schedule:window._cfg[s].schedule};}
 const r=await fetch(API+'/api/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 alert((await r.json()).ok?'已保存':'保存失败');}
async function test(k){const r=await fetch(API+'/api/test-send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scene:k})});
 alert((await r.json()).message||'已发送');}
load();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            data = HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif self.path == "/api/config":
            self._send(config.load_recipients())
        else:
            self._send({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        if self.path == "/api/config":
            with open(config.RECIPIENTS_FILE, "w", encoding="utf-8") as f:
                json.dump(body, f, ensure_ascii=False, indent=2)
            self._send({"ok": True})
        elif self.path == "/api/test-send":
            import cards
            scene = body.get("scene", "daily")
            targets = config.load_recipients().get(scene, {}).get("targets") or []
            s = config.load_settings() or {}
            me = s.get("feishu", {}).get("self_open_id", "")
            if not me:
                self._send({"ok": False, "message": "未配置自测 open_id"})
                return
            ck = cards.card("测试消息", "收件人配置面板", "blue", ["这是一条测试消息，收到即表示配置正确。"])
            import lark_client as L
            d, raw = L.send_message(ck, me, "user")
            self._send({"ok": L.ok(d), "message": "测试卡片已发送" if L.ok(d) else L.trim(raw, 200)})
        else:
            self._send({"ok": False, "error": "not found"}, 404)


def serve(port=8765):
    srv = HTTPServer(("127.0.0.1", port), Handler)
    print("收件人配置面板：http://127.0.0.1:%d" % port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
