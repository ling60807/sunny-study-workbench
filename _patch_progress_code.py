#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""断言式补丁：给 index.html 注入「进度码」功能（GitHub 静态版跨设备手动汇总）"""
import io, sys

P = "index.html"
s = io.open(P, encoding="utf-8").read()

def rep(old, new, tag):
    global s
    n = s.count(old)
    if n != 1:
        print("FAIL [%s]: 匹配 %d 次（期望1）" % (tag, n)); sys.exit(1)
    s = s.replace(old, new, 1)
    print("OK [%s]" % tag)

# 1) 版本号
rep("const APP_VER='2026.11.29-v18-videofullscreen';",
    "const APP_VER='2026.12.01-v19-progresscode';", "版本号")

# 2) 在 exportData 前插入进度码函数
anchor = "function exportData(){"
code = r'''
/* ════════ 进度码（GitHub 静态版跨设备手动汇总）════════
   只打包排名核心字段，压成一段可复制的文本；导入时按 kid id 取「每人最高分」合并，
   绝不覆盖别人更低的设备数据；同 id 且同名才合并，避免串号。 */
function _pcPack(){
  const core=S.kids.map(function(k){
    return {id:k.id,n:k.name,a:k.av,s:Math.round(k.sun||0),st:Math.round(k.streak||0),
            hd:(k.hardSun||0),d:(k.days||[]).length,hdays:(k.hardDays||[]).length};
  });
  return {v:1,date:today(),kids:core,p100:(S.p100||{})};
}
function exportProgressCode(){
  try{
    const raw=JSON.stringify(_pcPack());
    const code=btoa(unescape(encodeURIComponent(raw)));
    const ta=document.getElementById('pcCode');
    if(ta){ta.value=code;ta.classList.remove('hide');ta.select();}
    try{document.execCommand('copy');toast('进度码已复制，发到群里即可');}
    catch(e){toast('进度码已生成，请长按复制');}
  }catch(e){toast('生成失败：'+String(e&&e.message||e));}
}
function importProgressCode(){
  const ta=document.getElementById('pcCodeIn');
  if(!ta)return;
  const code=(ta.value||'').trim().replace(/\s+/g,'');
  if(!code){toast('请先粘贴进度码');return;}
  try{
    const raw=decodeURIComponent(escape(atob(code)));
    const d=JSON.parse(raw);
    if(!d||d.v!==1||!Array.isArray(d.kids))throw new Error('格式不对');
    let changed=0;
    d.kids.forEach(function(ext){
      const k=S.kids.find(function(x){return x.id===ext.id;});
      if(!k)return;
      // 只认同名（或对方名字为空），避免串号；取每人最高值
      if(ext.n&&k.name&&ext.n!==k.name)return;
      const before=Math.round(k.sun||0);
      const inc=Math.round(ext.s||0);
      if(inc>before){k.sun=inc;k.srcDate=d.date;changed++;}
      if((ext.st||0)>(k.streak||0))k.streak=ext.st;
      if(ext.a&&!k.av)k.av=ext.a;
    });
    // 百日项目分：按日期取最大值合并
    if(d.p100&&typeof d.p100==='object'){
      S.p100=S.p100||{};
      Object.keys(d.p100).forEach(function(id){
        S.p100[id]=S.p100[id]||{days:{}};
        const sd=d.p100[id].days||{};
        Object.keys(sd).forEach(function(dt){
          const a=sd[dt]||0,b=(S.p100[id].days||{})[dt]||0;
          if(a>b){S.p100[id].days=S.p100[id].days||{};S.p100[id].days[dt]=a;}
        });
      });
    }
    saveLocal();render();
    toast(changed?('已合并 '+changed+' 位小伙伴的最新进度'):'已收到进度码（自家分数已是最新）');
  }catch(e){toast('进度码无效：'+String(e&&e.message||e));}
}

'''
rep(anchor, code + anchor, "进度码函数")

# 3) 家长后台按钮区加两个入口
old_btns = '''      <button class="pp-btn" onclick="exportData()">📥 全部数据(JSON备份)</button>
    </div>`;'''
new_btns = '''      <button class="pp-btn" onclick="exportData()">📥 全部数据(JSON备份)</button>
    </div>
    <div class="pp-row pp-note" style="margin-top:10px">
      🔗 <b>进度码</b>（各自打卡后，用它把分数发给家长汇总；导入自动取每人最高分，不会覆盖）：<br>
      <button class="pp-btn" onclick="exportProgressCode()">📤 生成我的进度码</button>
      <textarea id="pcCode" class="pp-in" style="width:100%;height:56px;margin-top:6px;display:none;font-size:11px" readonly placeholder="进度码（自动生成，复制发群里）"></textarea>
      <textarea id="pcCodeIn" class="pp-in" style="width:100%;height:56px;margin-top:6px;font-size:11px" placeholder="粘贴小伙伴发来的进度码，点下面按钮合并"></textarea>
      <button class="pp-btn" onclick="importProgressCode()">📥 合并进度码</button>
    </div>`;'''
rep(old_btns, new_btns, "家长后台按钮")

# 4) exportProgressCode 里 textarea 默认 display:none，需要显示：改 remove('hide') 为 style.display
rep("if(ta){ta.value=code;ta.classList.remove('hide');ta.select();}",
    "if(ta){ta.value=code;ta.style.display='block';ta.select();}", "进度码文本框显示")

io.open(P, "w", encoding="utf-8").write(s)
print("DONE: index.html 已注入进度码功能")
