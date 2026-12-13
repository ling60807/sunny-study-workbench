import json, os

BUILD = os.getcwd()
SITE = os.path.join(os.path.dirname(BUILD), 'site')
IDX = os.path.join(SITE, 'index.html')

ctx = json.load(open(os.path.join(BUILD, 'eng_context_raw.json')))
verbs = json.load(open(os.path.join(BUILD, 'eng_verbs_raw.json')))

def js(s):
    return json.dumps(str(s), ensure_ascii=False)

def item(title, q, answers, hint):
    return "{t:%s,c:{kind:'quiz',q:[{q:%s,a:[%s],h:%s}]}}" % (
        js(title), js(q), ','.join(js(a) for a in answers), js(hint))

ctx_lines = [item('语境填空·%s组第%s题' % (x['group'], x['num']),
                  x['q'], [x['a']], x['h']) for x in ctx]
verb_lines = [item('三态·%s %s' % (x['base'], x['kind']),
                   x['q'], x['a'], '原形 %s → %s：%s' % (x['base'], x['kind'], x['src']))
              for x in verbs]

block = """
/* ═══════ v22.1 英语补充：不规则动词（来源：7英语不规则动词为主）═══════
   只新增两个独立精练单元，原有英语题 10 道与英语动词梯度完全不动 */
(function(){
  var sub=SUBJECTS.find(function(s){return s.id==='en';});
  if(!sub)return;
  sub.units.push({
    n:'📖 不规则动词·语境填空（%s题·补充）',
    sun:%s,
    t:[%s]
  });
  sub.units.push({
    n:'📖 不规则动词·三态默写（%s题·补充）',
    sun:%s,
    t:[%s]
  });
})();
""" % (len(ctx_lines), len(ctx_lines), ',\n'.join(ctx_lines),
       len(verb_lines), len(verb_lines), ',\n'.join(verb_lines))

html = open(IDX, encoding='utf-8').read()
anchor = '\n/* 兔小姐专属·任务打卡后开放的视频板块'
assert anchor in html, '找不到注入锚点'
html = html.replace(anchor, '\n' + block + anchor, 1)

old = "const APP_VER='2026.12.09-v22.0-realquestions';"
new = "const APP_VER='2026.12.13-v22.1-englishverbs';"
assert old in html
html = html.replace(old, new, 1)

open(IDX, 'w', encoding='utf-8').write(html)
open(os.path.join(SITE, 'ver.txt'), 'w').write('2026.12.13-v22.1-englishverbs')
print('注入完成：语境', len(ctx_lines), '三态', len(verb_lines))
