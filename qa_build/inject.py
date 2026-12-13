import json, os, shutil, re

ROOT = "/Users/lingmeng2008/WorkBuddy/2026-11-26-10-54-28/阳光学习能量站-PK云端"
SITE = os.path.join(ROOT, "site")
BUILD = os.path.join(ROOT, "qa_build")
IDX = os.path.join(SITE, "index.html")

math = json.load(open(os.path.join(BUILD, "math_raw.json")))
ch = json.load(open(os.path.join(BUILD, "ch_raw.json")))
sci = json.load(open(os.path.join(BUILD, "sci_raw.json")))

def js(s):
    return json.dumps(str(s), ensure_ascii=False)

html = open(IDX, encoding="utf-8").read()
orig_len = len(html)

# ---------- 1) 复制原图 ----------
qsrc = os.path.join(BUILD, "qimg")
qdst = os.path.join(SITE, "qimg")
os.makedirs(qdst, exist_ok=True)
used = set()
for q in math:
    if q.get("img"): used.add(q["img"])
for q in sci:
    if q.get("img"): used.add(q["img"])
for f in os.listdir(qsrc):
    if f in used:
        shutil.copy2(os.path.join(qsrc, f), os.path.join(qdst, f))
print("发布原图", len(used), "张")

# ---------- 2) 抽取原 ch / en 数组，保持语文原有题与英语完全不动 ----------
bstart = html.index("(function(){\n  /* q=题干")
bend = html.index("})();", bstart) + len("})();")
block = html[bstart:bend]

cs = block.index("    ch:[")
ce = block.index("    ],\n\n    /* ───── 数学", cs) + len("    ],")
ch_old = block[cs:ce]
es = block.index("    en:[")
ee = block.index("    ],\n\n    /* ───── 科学", es) + len("    ],")
en_old = block[es:ee]
print("保留原语文字节", len(ch_old), "原英语字节", len(en_old))

# ---------- 3) 生成新题库 ----------
# 数学：文字层乱码，题干以「见原图」为索引，原图为唯一真实题目；答案来自解析版
ma_lines = []
for q in math:
    typ = "单选填字母" if q["type"] == "choice" else "填空/解答填答案"
    stem = "📖 见上方原图第%s题（%s）" % (q["num"], typ)
    title = "七上·" + q["loc"].split("）")[0].replace("单元测试", "") + "·第%s题" % q["num"]
    ma_lines.append("T(%s,Q(%s,[%s],'',null,%s))" % (
        js(title), js(stem), js(q["a"][0]), js(q["img"])))

# 科学：文字清晰，选项去掉 A．前缀（渲染器会自动加字母）
sc_lines = []
for q in sci:
    opts = []
    for o in q["opts"][:4]:
        opts.append(re.sub(r"^[A-DＡ-Ｄ][．.]\s*", "", o))
    title = "科学第%s章·第%s题" % (q["ch"], q["num"])
    a = q["a"][0]
    h = "对照上方原图作答；正确答案 %s" % a
    sc_lines.append("T(%s,Q(%s,[%s],%s,%s,%s))" % (
        js(title), js(q["q"]), js(a), js(h),
        js(opts) if opts else "undefined", js(q["img"]) if q["img"] else "''"))

# 语文：每日一练挖空默写题（新增，不替换原有语文题）
ch_new = []
for q in ch:
    ch_new.append("T(%s,Q(%s,[%s],''))" % (
        js("七上每日一练·第%s天（%s）" % (q["day"], q["sub"])),
        js(q["q"]), js(q["a"])))

new_block = """(function(){
  /* q=题干 a=可接受答案 h=解析 o=选项 img=原题原图（qimg/ 目录）
     v22.0：数学/科学照搬用户原资料原题；数学因PDF文字层公式乱码，以逐题裁切原图为准 */
  function Q(q,a,h,o,img){var x={q:q,a:a,h:h};if(o)x.opts=o;if(img)x.img=img;return x;}
  function T(title,qtext,obj){return {t:title,c:{kind:'quiz',q:[obj||qtext]}};}

  var BANK={
    /* 语文：原有文学常识/名句等题完整保留（英语亦完全不动） */
%s,
    /* 数学：七上单元测试原卷 · 85 道原题（逐题原图 + 解析版答案） */
    ma:[
%s
    ],
    /* 英语：原样保留 */
%s,
    /* 科学：六年级四章单元检测 · 60 道原题（含图形原图） */
    sc:[
%s
    ]
  };

  var LABEL={ch:'语文',ma:'数学',en:'英语',sc:'科学'};
  Object.keys(BANK).forEach(function(sid){
    var arr=BANK[sid]; if(!arr||!arr.length)return;
    var sub=SUBJECTS.find(function(s){return s.id===sid;});
    if(!sub)return;
    sub.units.push({
      n:'📖 原题真题库·'+LABEL[sid]+'（精选'+arr.length+'题·一次性精练）',
      sun:arr.length,
      t:arr
    });
  });

  /* 语文新增：七上每日一练 58 天（空白版题干 + 答案版核对） */
  (function(){
    var sub=SUBJECTS.find(function(s){return s.id==='ch';});
    if(!sub)return;
    var arr=[%s];
    sub.units.push({
      n:'📖 七上语文每日一练（58天·%s题·新增）',
      sun:arr.length,
      t:arr
    });
  })();
})();""" % (
    ch_old,
    "\n".join(ma_lines),
    en_old,
    "\n".join(sc_lines),
    ",\n".join(ch_new),
    len(ch_new),
)

html = html[:bstart] + new_block + html[bend:]

# ---------- 4) quiz 渲染插入原图 ----------
assert "function renderContent(c,id){" in html
helper = """/* v22.0：题目原图（数学逐题裁图 / 科学内嵌图形），点图放大 */
function qimgHtml(x){
  if(!x||!x.img)return '';
  return '<div class="sb-imgbox" style="margin:8px 0 10px"><img class="sb-img" src="qimg/'+esc(x.img)+'" alt="题目原图" loading="lazy" onclick="sbZoom(this.src)"><div class="sb-ztip">🔍 点图放大看原题</div></div>';
}
"""
html = html.replace("function renderContent(c,id){", helper + "function renderContent(c,id){", 1)

reps = [
    ('<span class="qn">${i+1}. ${esc(x.q)}</span>${tag}${body}',
     '<span class="qn">${i+1}. ${esc(x.q)}</span>${tag}${qimgHtml(x)}${body}'),
    ('<span class="qn">${i+1}. ${esc(x.q)}</span>\n        <div class="qans">',
     '<span class="qn">${i+1}. ${esc(x.q)}</span>${qimgHtml(x)}\n        <div class="qans">'),
    ('<span class="qn">${i+1}. ${esc(x.q)}</span><input id="qi-${id}-${i}"',
     '<span class="qn">${i+1}. ${esc(x.q)}</span>${qimgHtml(x)}<input id="qi-${id}-${i}"'),
]
for old, new in reps:
    n = html.count(old)
    print("渲染插入点命中", n, repr(old[:48]))
    assert n >= 1, "渲染插入点未找到"
    html = html.replace(old, new)

# ---------- 5) 写回 + 版本号 ----------
open(IDX, "w", encoding="utf-8").write(html)
ver = "2026.12.09-v22.0-realquestions"
open(os.path.join(SITE, "ver.txt"), "w").write(ver)
print("index.html", orig_len, "->", len(html), "版本", ver)
print("题量 数学", len(math), "语文新增", len(ch), "科学", len(sci))
