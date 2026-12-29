# -*- coding: utf-8 -*-
"""手机端剪辑软件手势版歌词时间轴（三行不重叠 / 单行可覆盖加轨）"""
import json, os, base64, io, glob, subprocess, wave
import numpy as np
from PIL import Image

ROOT = os.environ.get('MV_PROJECT') or os.path.dirname(os.path.abspath(__file__))
SKILL_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
SKILL_DATA = os.path.join(SKILL_SCRIPTS, 'data')
ST = os.path.join(ROOT, 'handoff/assets/stills')
MASTER = os.path.join(ROOT, 'handoff/master.wav')
SHOTS = json.load(open(os.path.join(ROOT, 'handoff/audio/shots.json')))
SOURCE = json.load(open(os.path.join(ROOT, 'handoff/lyrics_source.json')))
DURATION = float(SHOTS[-1]['t1'])

def _rows_path():
    p = os.path.join(ROOT, 'handoff/audio/rows.json')
    if os.path.isfile(p):
        return p
    for c in (os.path.join(SKILL_DATA, 'rows_final.json'),
              os.path.join(ROOT, 'data', 'rows_final.json')):
        if os.path.isfile(c):
            return c
    raise FileNotFoundError('找不到歌词 rows.json')
ROWS = json.load(open(_rows_path()))

def _peaks():
    cache = os.path.join(ROOT, '.wave_peaks.json')
    if os.path.isfile(cache):
        return json.load(open(cache))
    with wave.open(MASTER, 'rb') as w:
        sr = w.getframerate(); n = w.getnframes(); ch = w.getnchannels(); sw = w.getsampwidth()
        raw = w.readframes(n)
    if sw == 2:
        x = np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768.0
    else:
        x = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    step = int(round(sr * 0.05)); m = int(np.ceil(len(x) / step))
    out = [int(round(100 * np.max(np.abs(x[i * step:(i + 1) * step])))) for i in range(m)]
    json.dump(out, open(cache, 'w'))
    return out
PEAKS = _peaks()

def _audio_b64():
    cache = os.path.join(ROOT, '.master_embed.mp3')
    if not os.path.isfile(cache) or os.path.getsize(cache) < 100000:
        subprocess.check_call(['ffmpeg', '-y', '-loglevel', 'error', '-i', MASTER,
                               '-b:a', '128k', cache])
    return base64.b64encode(open(cache, 'rb').read()).decode()
AUDIO_B64 = _audio_b64()

thumbs = {}
for s in SHOTS:
    f = s['p']
    hits = glob.glob(os.path.join(ST, f + '.*'))
    if not hits:
        thumbs[f] = ''
        continue
    p = sorted(hits, key=lambda q: ('.png' not in q.lower(), q))[0]
    im = Image.open(p).convert('RGB').resize((126, 224), Image.LANCZOS)
    buf = io.BytesIO(); im.save(buf, 'JPEG', quality=70)
    thumbs[f] = 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()

data = {
    'rows': ROWS,
    'shots': [{'p': s['p'], 't0': s['t0'], 't1': s['t1']} for s in SHOTS],
    'thumbs': thumbs,
    'peaks': PEAKS,
    'bin': 0.05,
    'duration': DURATION,
    'source': [{'label': sec['label'], 'lines': sec['lines']} for sec in SOURCE['sections']],
}
payload = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')

html = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>水泥季节 · 歌词时间轴</title>
<style>
:root{--bg:#0f1218;--panel:#181d26;--panel2:#202838;--line:#2e3849;--txt:#edf1f8;--mut:#94a2b8;--acc:#f0b94b;--blue:#59a5ff;--ok:#4fd08d}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{margin:0;background:var(--bg);color:var(--txt);font:14px/1.45 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
button,input{font:inherit;color:inherit;font-size:16px}
button{cursor:pointer;background:var(--panel2);border:1px solid var(--line);border-radius:8px;padding:8px 12px;min-height:40px;white-space:nowrap}
button.primary{background:var(--acc);color:#15191f;border-color:var(--acc);font-weight:700}
button.danger{border-color:#6b3438;color:#ff9d9d}
.top{position:sticky;top:0;z-index:40;background:rgba(15,18,24,.98);border-bottom:1px solid var(--line);padding:6px 8px;display:flex;gap:5px;align-items:center}
#clock{font-variant-numeric:tabular-nums;color:var(--acc);font-weight:700;font-size:11.5px;white-space:nowrap;letter-spacing:-.2px;flex:none}
.sp{flex:1;min-width:2px}
.top button{font-size:13px;padding:7px 11px;min-height:36px}
.modes{display:inline-flex;gap:2px;background:var(--panel2);border:1px solid var(--line);border-radius:6px;padding:2px;flex:none}
.modes button{min-height:24px;padding:2px 6px;font-size:10px;background:transparent;border-color:transparent;color:var(--mut);border-radius:4px}
.modes button.on{background:var(--acc);color:#15191f;font-weight:700;border-color:var(--acc)}
#copy{position:static;transform:none;min-height:24px;padding:2px 6px;font-size:10px;border-radius:6px;flex:none}
#play{position:fixed;right:16px;bottom:calc(18px + env(safe-area-inset-bottom,0px));z-index:50;width:58px;height:58px;min-height:58px;border-radius:50%;font-size:21px;padding:0;box-shadow:0 6px 22px rgba(0,0,0,.55);border:2px solid #ffe2a0}
.wrap{padding:7px 8px 86px;display:flex;flex-direction:column;gap:7px;max-width:1180px;margin:0 auto}
#curline{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:4px 8px;text-align:center;height:84px;display:flex;flex-direction:column;justify-content:center;flex:none}
#curzh{width:100%;height:32px;display:flex;flex-direction:column;justify-content:center;align-items:center;font-weight:700;min-width:0}
#curzh div{max-width:100%;line-height:30px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#curen{font-size:11px;color:var(--mut);height:14px;line-height:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#curmeta{font-size:10px;color:var(--blue);height:13px;line-height:13px;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden}
.tip{font-size:11px;color:var(--mut);display:none}
#mini{width:100%;height:40px;display:block;touch-action:none;border-radius:7px;background:#111620;border:1px solid var(--line)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:6px}
#tlwrap{overflow-x:auto;overflow-y:hidden;background:#111620;border:1px solid var(--line);border-radius:7px;scrollbar-width:none}
#tlwrap::-webkit-scrollbar{display:none}
#tlcontent{position:relative;height:278px;touch-action:none}
#ruler{position:relative;height:32px;background:#1d283b;border-bottom:2px solid #5a7299;touch-action:none;cursor:pointer}
#ruler .tick{position:absolute;top:0;bottom:0;border-left:1px solid #3b4960;padding-left:4px;font-size:12px;color:#a9b7cc;line-height:30px;font-variant-numeric:tabular-nums;pointer-events:none}
#wave{position:relative;height:98px;border-bottom:1px solid var(--line);touch-action:none}
#wave canvas{width:100%;height:98px;display:block;pointer-events:none}
#lanes{position:relative}
.lane{position:relative;height:148px;border-bottom:1px solid #202938;touch-action:none}
.lane:last-child{border-bottom:none}
body.m-single .lane{height:107px}
.lane .llab{position:absolute;left:6px;top:3px;font-size:11px;color:#5b6a80;pointer-events:none;z-index:1}
.clip{position:absolute;top:18px;height:110px;border-radius:7px;background:linear-gradient(180deg,#3478d2,#2760ab);border:1px solid #82bcff;overflow:hidden;touch-action:none;user-select:none;box-shadow:0 2px 6px rgba(0,0,0,.4)}
body.m-single .clip{top:14px;height:78px}
.clip.sel{background:linear-gradient(180deg,#eab246,#c88b25);border-color:#ffe4a8;z-index:6;box-shadow:0 0 0 2px #ffe4a8,0 3px 10px rgba(0,0,0,.5)}
.clip.playing{filter:brightness(1.2)}
body.m-merge .clip.dim{opacity:.24;pointer-events:none;filter:grayscale(.6)}
body.m-merge .clip.cand{border:2px dashed #ffe4a8;box-shadow:0 0 0 2px rgba(240,185,75,.35);z-index:5}
body.m-merge .clip.cand::after{content:"＋";position:absolute;right:20px;top:4px;color:#fff;font-size:16px;font-weight:800;text-shadow:0 1px 3px #000}
.clip .txt{position:absolute;left:17px;right:17px;top:0;bottom:0;display:flex;align-items:center;font-size:17px;font-weight:600;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none;text-shadow:0 1px 2px rgba(0,0,0,.55)}
body.m-single .clip .txt{font-size:15px}
.clip .hd{position:absolute;top:0;bottom:0;width:15px;touch-action:none;cursor:ew-resize;z-index:3;background:linear-gradient(90deg,rgba(255,255,255,.32),rgba(255,255,255,0))}
.clip .hd.l{left:0}
.clip .hd.r{right:0;transform:scaleX(-1)}
.clip .hd::after{content:"";position:absolute;left:6px;top:22px;bottom:22px;width:3px;background:rgba(255,255,255,.9);border-radius:2px}
.joint{position:absolute;top:130px;height:148px;width:16px;margin-left:-8px;z-index:9;touch-action:none;cursor:ew-resize;display:flex;align-items:center;justify-content:center}
.joint::before{content:"";position:absolute;top:12px;bottom:12px;left:7px;width:2px;background:rgba(240,185,75,.9);border-radius:2px;box-shadow:0 0 6px rgba(240,185,75,.5)}
.joint b{position:relative;z-index:1;background:var(--acc);color:#15191f;border-radius:50%;width:20px;height:20px;line-height:20px;text-align:center;font-size:11px;font-weight:800;box-shadow:0 1px 5px rgba(0,0,0,.6)}
.joint:active b{background:#fff}
#ph{position:absolute;top:0;bottom:0;width:2px;background:var(--acc);box-shadow:0 0 8px var(--acc);pointer-events:none;z-index:20}
#ph::before{content:"";position:absolute;top:0;left:-6px;border-left:7px solid transparent;border-right:7px solid transparent;border-top:10px solid var(--acc)}
.vrow{display:flex;align-items:center;gap:4px;margin-top:5px;min-height:24px}
#valid{font-size:11px;color:var(--ok);padding-left:2px;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#valid.err{color:#f26363}
#valid.warn{color:var(--acc)}
.usp{display:inline-flex;gap:3px;flex:none}
.usp button{min-height:22px;padding:2px 6px;font-size:11px;border-radius:5px}
.usp button:disabled{opacity:.32;cursor:default}
details{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:4px 9px}
details summary{cursor:pointer;color:var(--blue);font-size:13px;font-weight:600;padding:2px 0}
.fields{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:8px}
.fields label{font-size:11px;color:var(--mut);display:block;margin-bottom:3px}
input.txt,input.num{width:100%;background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:8px;font-size:16px}
input.txt:focus,input.num:focus{outline:none;border-color:var(--acc)}
.num{font-variant-numeric:tabular-nums}
.ops{display:flex;gap:6px;flex-wrap:wrap;margin-top:9px}
.ops button{flex:1;min-width:92px;font-size:14px}
.ops button:disabled{opacity:.35;cursor:default}
.ops button.on{background:var(--acc);color:#15191f;border-color:var(--acc);font-weight:700}
#toast{position:fixed;left:50%;bottom:calc(88px + env(safe-area-inset-bottom,0px));transform:translateX(-50%);background:var(--acc);color:#16191f;font-weight:700;padding:9px 15px;border-radius:8px;display:none;z-index:99;box-shadow:0 6px 22px rgba(0,0,0,.5);max-width:92vw;text-align:center}
.hint{font-size:11px;color:var(--mut);line-height:1.6;margin-top:8px}
.srcrow{padding:5px 0;border-bottom:1px solid #232b37;font-size:12px}
.srcrow b{color:var(--acc);margin-right:6px}
.srcrow .en{color:var(--mut);display:block}
@media(max-width:340px){#clock{font-size:10.5px}#copy{font-size:9.5px;padding:2px 5px}.modes button{font-size:9.5px;padding:2px 5px}}
@media(min-width:860px){#curzh div{font-size:24px}.wrap{padding:12px}}
</style>
</head>
<body class="m-three">
<div class="top">
  <span id="clock">00:00.00 / 02:59.84</span>
  <span class="sp"></span>
  <span class="modes"><button id="mThree" class="on">三行</button><button id="mSingle">单行</button></span>
  <button id="copy" class="primary">复制JSON</button>
</div>
<div class="wrap">
  <div id="curline"><div id="curzh">片头 / 无字幕</div><div id="curen"></div><div id="curmeta"></div></div>
  <canvas id="mini"></canvas>
  <div class="card">
    <div id="tlwrap"><div id="tlcontent">
      <div id="ruler"></div>
      <div id="wave"><canvas id="wavecv"></canvas></div>
      <div id="lanes"><div class="lane"><span class="llab">轨1</span></div></div>
      <div id="ph"></div>
    </div></div>
    <div class="vrow"><span id="valid"></span><span class="usp"><button id="splitPunct" title="按标点优先级把选中句拆成多条">拆分</button><button id="mergeGo" title="合并选中的相邻句">合并</button><button id="dup" title="复制选中句接在后面">复制</button><button id="undo" title="撤销上一步" disabled>↶</button><button id="redo" title="重做" disabled>↷</button></span></div>
  </div>
  <details id="editcard">
    <summary id="selinfo">编辑选中歌词（点上方任意歌词块）</summary>
    <div class="fields">
      <div><label>中文歌词</label><input class="txt" id="ezh" placeholder="中文"></div>
      <div><label>English</label><input class="txt" id="een" placeholder="English"></div>
      <div><label>进入时间 i（秒）</label><input class="num" id="ei" type="number" step="0.01"></div>
      <div><label>退出时间 o（秒）</label><input class="num" id="eo" type="number" step="0.01"></div>
    </div>
    <div class="ops">
      <button id="playSel">▶ 从头听</button>
      <button id="setI">i ← 当前</button>
      <button id="setO">o ← 当前</button>
      <button id="split">在播放头切开</button>
      <button id="delSel" class="danger">删除本行</button>
    </div>
  </details>
  <details>
    <summary>原词对照</summary>
    <div id="src"></div>
  </details>
</div>
<button id="play" class="primary">▶</button>
<div id="toast"></div>
<audio id="aud" src="data:audio/mpeg;base64,__AUDIO__" preload="metadata"></audio>
<script>
const D=__PAYLOAD__;
let rows=JSON.parse(JSON.stringify(D.rows));
let mode='three', pps=40, sel=null, drag=null, pan=null, scrubbing=false, autoFollow=true;
let merge=null, hist=[], hpos=0;
const DUR=D.duration, $=id=>document.getElementById(id), aud=$('aud');
const tlwrap=$('tlwrap'), tlc=$('tlcontent'), laneBox=$('lanes'), ph=$('ph');
function fmt(t){t=Math.max(0,t||0);const m=Math.floor(t/60),s=t-m*60;return String(m).padStart(2,'0')+':'+s.toFixed(2).padStart(5,'0')}
function toast(s){const e=$('toast');e.textContent=s;e.style.display='block';clearTimeout(e._t);e._t=setTimeout(()=>e.style.display='none',1600)}
function clamp(v,a,b){return Math.max(a,Math.min(b,v))}
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function curAt(t){let c=-1;for(let k=0;k<rows.length;k++){if(rows[k].i<=t)c=k;else break}return c}
function syncSO(r){r.s=+(r.i+0.08).toFixed(2);r.e=+Math.max(r.s+0.05,r.o-0.06).toFixed(2)}
function sortRows(){rows.sort((a,b)=>a.i-b.i);rows.forEach((r,k)=>r.k=k+1)}
function exportRows(){sortRows();return rows.map(r=>({k:r.k,mem:r.mem||[],zh:r.zh,en:r.en,s:r.s,e:r.e,i:r.i,o:r.o,z:r.z||1.0}))}
function bounds(k){
  const lo=k>0?rows[k-1].o:0;
  const hi=k<rows.length-1?rows[k+1].i:DUR;
  return [lo,hi];
}
function validate(){
  let bad=new Set(),warn=0;
  rows.forEach((r,k)=>{
    if(!(r.i<r.o))bad.add(r);
    if(k>0&&r.i<rows[k-1].i)bad.add(r),bad.add(rows[k-1]);
    else if(k>0&&r.i<rows[k-1].o-0.02){if(mode==='three')bad.add(r),bad.add(rows[k-1]);else warn++}
  });
  const e=$('valid');
  if(bad.size){e.textContent='✗ '+bad.size+'行异常';e.className='err'}
  else if(warn){e.textContent='⚠ '+warn+'行重叠';e.className='warn'}
  else {e.textContent='✓ '+rows.length+'行'+(mode==='three'?' · 无重叠':'');e.className=''}
  if(merge){e.textContent='合并中 · 选'+merge.ids.length+'条';e.className='warn'}
  return bad;
}
function drawRuler(){
  const el=$('ruler');el.innerHTML='';
  for(let t=0;t<=DUR;t+=5){
    const d=document.createElement('div');d.className='tick';d.style.left=(t*pps)+'px';
    d.textContent=(t%10===0)?(t+'s'):'';el.appendChild(d);
  }
}
function drawWave(){
  const cv=$('wavecv'),w=Math.ceil(DUR*pps),h=98;
  cv.width=w;cv.height=h;cv.style.width=w+'px';cv.parentElement.style.width=w+'px';
  const ctx=cv.getContext('2d');ctx.fillStyle='#111620';ctx.fillRect(0,0,w,h);
  const n=D.peaks.length;
  for(let x=0;x<w;x++){
    const b0=Math.floor(x/(pps*D.bin)),b1=Math.min(n,Math.max(b0+1,Math.ceil((x+1)/(pps*D.bin))));
    let mx=0;for(let b=b0;b<b1;b++)if(D.peaks[b]>mx)mx=D.peaks[b];
    if(mx<2)continue;
    const hh=Math.max(1,mx/100*(h-10));ctx.fillStyle='#4d83bd';ctx.fillRect(x,(h-hh)/2,1,hh);
  }
}
function laneCount(){
  if(mode==='three')return 1;
  let n=0,end=[];
  rows.forEach(r=>{let tr=end.findIndex(e=>e<=r.i+0.001);if(tr<0){tr=end.length;end.push(0)}end[tr]=r.o;n=Math.max(n,end.length)});
  return Math.max(2,n);
}
function ensureLanes(n){
  while(laneBox.children.length<n){const d=document.createElement('div');d.className='lane';d.innerHTML='<span class="llab">轨'+(laneBox.children.length+1)+'</span>';laneBox.appendChild(d)}
  while(laneBox.children.length>n)laneBox.lastElementChild.remove();
  Array.from(laneBox.children).forEach((l,k)=>l.querySelector('.llab').textContent='轨'+(k+1));
  tlc.style.height=(130+(mode==='three'?148:n*107))+'px';
}
function drawClips(){
  laneBox.querySelectorAll('.clip').forEach(c=>c.remove());
  tlc.querySelectorAll('.joint').forEach(j=>j.remove());
  const n=laneCount();ensureLanes(n);
  const end=new Array(n).fill(0);
  rows.forEach((r,k)=>{
    let tr=0;
    if(mode==='three')end[0]=r.o;
    else{tr=end.findIndex(e=>e<=r.i+0.001);if(tr<0)tr=end.length-1;end[tr]=r.o}
    let cl='clip'+(r===sel?' sel':'');
    if(merge){
      if(merge.ids.includes(k))cl+=' sel';
      else if(merge.cand.includes(k))cl+=' cand';
      else cl+=' dim';
    }
    const d=document.createElement('div');d.className=cl;
    d.style.left=(r.i*pps)+'px';d.style.width=Math.max(22,(r.o-r.i)*pps)+'px';
    d.dataset.id=k;
    d.title=r.zh+' ['+fmt(r.i)+'–'+fmt(r.o)+']';
    const lh=document.createElement('div');lh.className='hd l';lh.dataset.mode='l';
    const rh=document.createElement('div');rh.className='hd r';rh.dataset.mode='r';
    const tx=document.createElement('div');tx.className='txt';tx.textContent=r.zh;
    d.appendChild(lh);d.appendChild(rh);d.appendChild(tx);
    laneBox.children[tr].appendChild(d);
  });
  if(mode==='three'&&!merge){
    for(let k=0;k<rows.length-1;k++){
      if(Math.abs(rows[k].o-rows[k+1].i)<=0.06){
        const j=document.createElement('div');j.className='joint';j.dataset.k=k;
        j.style.left=(rows[k].o*pps)+'px';j.innerHTML='<b>⇄</b>';
        j.title='拖动调整 '+(k+1)+' / '+(k+2)+' 句分界点';
        tlc.appendChild(j);
      }
    }
  }
  validate();
}
function updateClipDOM(r){
  const c=tlc.querySelector('.clip[data-id="'+rows.indexOf(r)+'"]');
  if(!c)return;
  c.style.left=(r.i*pps)+'px';c.style.width=Math.max(22,(r.o-r.i)*pps)+'px';
  c.querySelector('.txt').textContent=r.zh;c.title=r.zh+' ['+fmt(r.i)+'–'+fmt(r.o)+']';
}
function drawMini(){
  const cv=$('mini'),w=cv.clientWidth||360,h=40;
  cv.width=w*2;cv.height=h*2;
  const ctx=cv.getContext('2d');ctx.scale(2,2);
  ctx.fillStyle='#111620';ctx.fillRect(0,0,w,h);
  const sx=w/DUR;
  for(let x=0;x<w;x++){
    const b0=Math.floor(x/sx/D.bin),b1=Math.min(D.peaks.length,Math.max(b0+1,Math.floor((x+1)/sx/D.bin)));
    let mx=0;for(let b=b0;b<b1;b++)if(D.peaks[b]>mx)mx=D.peaks[b];
    if(mx<2)continue;
    const hh=Math.max(1,mx/100*28);ctx.fillStyle='#4172a8';ctx.fillRect(x,30-hh/2,1,hh);
  }
  ctx.fillStyle='rgba(240,185,75,.6)';rows.forEach(r=>ctx.fillRect(r.i*sx,35,Math.max(1,(r.o-r.i)*sx),3));
  ctx.fillStyle='rgba(89,165,255,.22)';ctx.fillRect(tlwrap.scrollLeft/pps*sx,0,tlwrap.clientWidth/pps*sx,h);
  ctx.strokeStyle='#f0b94b';ctx.lineWidth=1.5;
  const px=aud.currentTime*sx;ctx.beginPath();ctx.moveTo(px,0);ctx.lineTo(px,h);ctx.stroke();
}
function fitZh(){
  const el=$('curzh');el.innerHTML='';
  const d=document.createElement('div');d.textContent=el.dataset.raw||'';el.appendChild(d);
  let fs=21;
  while(fs>12){d.style.fontSize=fs+'px';if(d.scrollWidth<=d.clientWidth+1)break;fs--}
}
function fitEn(){
  const el=$('curen');let fs=11;
  while(fs>8){el.style.fontSize=fs+'px';if(el.scrollWidth<=el.clientWidth+1)break;fs--}
}
function drawPreview(t){
  const cur=curAt(t);
  if(cur>=0){
    const r=rows[cur];
    $('curzh').dataset.raw=r.zh;fitZh();
    $('curen').textContent=r.en;fitEn();
    $('curmeta').textContent='第 '+(cur+1)+' / '+rows.length+' 行 · '+fmt(r.i)+' – '+fmt(r.o);
  } else {$('curzh').dataset.raw='片头 / 无字幕';fitZh();$('curen').textContent='';$('curmeta').textContent=''}
  $('clock').textContent=fmt(t)+' / '+fmt(DUR);
  ph.style.left=(t*pps)+'px';
  tlc.querySelectorAll('.clip.playing').forEach(c=>c.classList.remove('playing'));
  if(cur>=0){const c=tlc.querySelector('.clip[data-id="'+cur+'"]');if(c)c.classList.add('playing')}
  if(autoFollow&&!drag&&!pan){
    const x=t*pps,left=tlwrap.scrollLeft,vw=tlwrap.clientWidth;
    if(x<left+vw*0.08||x>left+vw*0.92) tlwrap.scrollLeft=clamp(x-vw*0.3,0,Math.max(0,DUR*pps+40-vw));
  }
  drawMini();
}
function syncEdit(){
  if(!sel){$('selinfo').textContent='编辑选中歌词（点上方任意歌词块）';$('ezh').value='';$('een').value='';$('ei').value='';$('eo').value='';return}
  $('selinfo').textContent='编辑第 '+(rows.indexOf(sel)+1)+' 行 · '+fmt(sel.i)+' – '+fmt(sel.o);
  $('ezh').value=sel.zh;$('een').value=sel.en;$('ei').value=sel.i;$('eo').value=sel.o;
}
function rebuild(){tlc.style.width=Math.ceil(DUR*pps+40)+'px';drawRuler();drawWave();drawClips();syncEdit();drawPreview(aud.currentTime)}
function followNow(){autoFollow=true;const t=aud.currentTime;tlwrap.scrollLeft=clamp(t*pps-tlwrap.clientWidth*0.3,0,Math.max(0,DUR*pps+40-tlwrap.clientWidth));drawPreview(t)}
function resolveOverlaps(){
  sortRows();let n=0;
  for(let k=1;k<rows.length;k++){
    if(rows[k].i<rows[k-1].o-0.02){
      n++;rows[k].i=rows[k-1].o;
      if(rows[k].o<=rows[k].i+0.15)rows[k].o=+(rows[k].i+0.3).toFixed(2);
      syncSO(rows[k]);
    }
  }
  sortRows();return n;
}
function setMode(m){
  if(mode===m)return;
  if(merge)exitMerge();
  const t=aud.currentTime;
  mode=m;pps=(mode==='three')?40:28;
  document.body.className=(mode==='three')?'m-three':'m-single';
  $('mThree').classList.toggle('on',mode==='three');
  $('mSingle').classList.toggle('on',mode==='single');
  let msg='';
  if(mode==='three'){const n=resolveOverlaps();if(n){msg='已消除 '+n+' 处重叠';pushHist()}}
  rebuild();aud.currentTime=t;followNow();
  toast(msg||(mode==='three'?'三行：不重叠，拖 ⇄ 改分界':'单行：可覆盖，自动加轨'));
}
$('mThree').onclick=()=>setMode('three');
$('mSingle').onclick=()=>setMode('single');

/* 撤销 / 重做 */
function snap(){return JSON.stringify(rows)}
function updHist(){$('undo').disabled=hpos<=0;$('redo').disabled=hpos>=hist.length-1}
function pushHist(){
  const s=snap();if(hist[hpos]===s)return;
  hist=hist.slice(0,hpos+1);hist.push(s);
  if(hist.length>80)hist.shift();
  hpos=hist.length-1;updHist();
}
function restoreHist(s){
  if(merge)exitMerge();
  rows=JSON.parse(s);sel=null;sortRows();drawClips();syncEdit();drawPreview(aud.currentTime);updHist();
}
function undo(){if(hpos>0){hpos--;restoreHist(hist[hpos]);toast('已撤销')}}
function redo(){if(hpos<hist.length-1){hpos++;restoreHist(hist[hpos]);toast('已重做')}}
$('undo').onclick=undo;
$('redo').onclick=redo;

/* 按标点拆分 / 合并相邻歌词 */
const LEVELS=[
  {name:'句号',zh:/。+/,en:/[.]+/},
  {name:'叹号',zh:/[！!]+/,en:/[！!]+/},
  {name:'问号',zh:/[？?]+/,en:/[？?]+/},
  {name:'破折号',zh:/(?:——|—|–|--)+/,en:/(?:——|—|–|--)+/},
  {name:'省略号',zh:/(?:……|…|\.\.\.)+/,en:/(?:……|…|\.\.\.)+/},
  {name:'分号',zh:/[；;]+/,en:/[；;]+/},
  {name:'逗号',zh:/[，,]+/,en:/[，,]+/},
  {name:'顿号',zh:/[、]+/,en:null}
];
function splitByPunct(){
  const k=sel?rows.indexOf(sel):-1;
  if(k<0){toast('先点一个歌词块');return}
  const r=rows[k];
  const lev=LEVELS.find(L=>L.zh.test(r.zh));
  if(!lev){toast('这句没有可拆分的标点');return}
  const zp=r.zh.split(new RegExp(lev.zh.source,'g')).map(s=>s.trim()).filter(Boolean);
  if(zp.length<2){toast('这句没有可拆分的标点');return}
  const n=zp.length,total=r.o-r.i;
  let enParts=lev.en?r.en.split(new RegExp(lev.en.source,'g')).map(s=>s.trim()).filter(Boolean):[];
  if(enParts.length!==n){
    const words=r.en.replace(/[,，。.;；！!？?、—…]/g,' ').trim().split(/\s+/).filter(Boolean);
    enParts=words.length>=n?Array.from({length:n},(_,j)=>words.slice(Math.floor(j*words.length/n),Math.floor((j+1)*words.length/n)).join(' ')):[r.en].concat(Array(n-1).fill(''));
  }
  const w=zp.map(s=>Math.max(1,s.length)),sum=w.reduce((a,b)=>a+b,0);
  const out=[];let t=r.i;
  for(let j=0;j<n;j++){
    const o=j===n-1?r.o:+(t+Math.max(0.45,total*w[j]/sum)).toFixed(2);
    out.push({k:0,mem:j===0?(r.mem||[]):[],zh:zp[j],en:enParts[j]||'',
      s:+(t+0.08).toFixed(2),e:+Math.max(t+0.13,o-0.06).toFixed(2),i:+t.toFixed(2),o:+o.toFixed(2),z:r.z||1});
    t=o;
  }
  rows.splice(k,1,...out);sortRows();sel=out[0];
  pushHist();drawClips();syncEdit();drawPreview(aud.currentTime);
  toast('按'+lev.name+'拆成 '+n+' 条');
}
function duplicateRow(){
  const k=sel?rows.indexOf(sel):-1;
  if(k<0){toast('先点一个歌词块');return}
  const r=rows[k],len=Math.max(0.5,+(r.o-r.i).toFixed(2));
  let i=+r.o.toFixed(2),o=+(i+len).toFixed(2);
  if(o>DUR){o=DUR;i=Math.max(r.o,+(o-len).toFixed(2))}
  const c=JSON.parse(JSON.stringify(r));
  c.k=0;c.i=i;c.o=o;c.s=+(i+0.08).toFixed(2);c.e=+Math.max(c.s+0.05,o-0.06).toFixed(2);
  rows.splice(k+1,0,c);sortRows();sel=c;
  pushHist();drawClips();syncEdit();drawPreview(aud.currentTime);
  toast('已复制，可改文字并拖到需要的位置');
}
function setOpsDisabled(v){
  ['playSel','setI','setO','split','delSel','dup','ezh','een','ei','eo'].forEach(id=>$(id).disabled=v);
}
function mergeRange(){const a=merge.ids.slice().sort((x,y)=>x-y);return [a[0],a[a.length-1]]}
function mergeCand(){
  const [lo,hi]=mergeRange(),c=[];
  if(lo>0)c.push(lo-1);
  if(hi<rows.length-1)c.push(hi+1);
  return c;
}
function startMerge(){
  if(!sel){toast('先点一个歌词块');return}
  const k=rows.indexOf(sel);
  merge={anchor:k,ids:[k],cand:[]};merge.cand=mergeCand();
  document.body.classList.add('m-merge');
  $('splitPunct').textContent='✕取消';
  $('mergeGo').textContent='✓完成';
  $('mergeGo').classList.add('on');
  setOpsDisabled(true);
  drawClips();validate();
}
function exitMerge(){
  merge=null;document.body.classList.remove('m-merge');
  $('splitPunct').textContent='拆分';
  $('mergeGo').textContent='合并';
  $('mergeGo').classList.remove('on');
  setOpsDisabled(false);
  drawClips();validate();
}
function mergePick(k){
  if(!merge)return;
  const [lo,hi]=mergeRange();
  if(merge.cand.includes(k)){
    const nlo=k===lo-1?lo-1:lo,nhi=k===hi+1?hi+1:hi;
    merge.ids=Array.from({length:nhi-nlo+1},(_,j)=>nlo+j);
    merge.cand=mergeCand();sel=rows[merge.anchor];
    drawClips();validate();syncEdit();
    toast('已选 '+merge.ids.length+' 条');
  } else if(merge.ids.includes(k)&&k!==merge.anchor&&merge.ids.length>1){
    const nlo=k===lo?lo+1:lo,nhi=k===hi?hi-1:hi;
    merge.ids=Array.from({length:nhi-nlo+1},(_,j)=>nlo+j);
    merge.cand=mergeCand();drawClips();validate();
  }
}
function finishMerge(){
  if(!merge)return;
  const [lo,hi]=mergeRange();
  if(hi-lo<1){toast('再点一个相邻的歌词块加入');return}
  const seg=rows.slice(lo,hi+1);
  const jz=(a,b)=>/[，,。.;；！!？?]$/.test(a)?a+b:a+'，'+b;
  const je=(a,b)=>/[,.;!?]\s*$/.test(a)?a+' '+b:a+', '+b;
  const zh=seg.map(x=>x.zh).filter(Boolean).reduce(jz);
  const en=seg.map(x=>x.en||'').filter(Boolean).reduce((a,b)=>a?je(a,b):b,'');
  const m={k:0,mem:(seg.find(x=>x.mem&&x.mem.length)||{}).mem||[],zh,en,
    s:seg[0].s,e:seg[seg.length-1].e,i:seg[0].i,o:seg[seg.length-1].o,z:1};
  syncSO(m);
  const n=seg.length;
  rows.splice(lo,seg.length,m);sortRows();sel=m;
  exitMerge();pushHist();drawClips();syncEdit();drawPreview(aud.currentTime);
  toast('已合并 '+n+' 条字幕');
}
$('splitPunct').onclick=()=>{if(merge)exitMerge();else splitByPunct()};
$('mergeGo').onclick=()=>{if(merge)finishMerge();else startMerge()};
$('dup').onclick=()=>{if(merge)return;duplicateRow()};

/* 手势：接缝分界线 / 空白平移 / 歌词块实时拖动 / 刻度条定位 */
function timeAtX(x){const rect=tlc.getBoundingClientRect();return clamp((x-rect.left)/pps,0,DUR)}
tlc.addEventListener('pointerdown',e=>{
  const joint=e.target.closest('.joint');
  if(joint&&mode==='three'&&!merge){
    const jk=+joint.dataset.k,a=rows[jk],b=rows[jk+1];
    const lo=jk>0?rows[jk-1].i+0.3:0;
    const hi=jk+2<rows.length?rows[jk+2].o-0.3:DUR;
    drag={mode:'joint',jk,a,b,x0:e.clientX,t0:a.o,lo,hi};
    sel=null;tlc.querySelectorAll('.clip.sel').forEach(c=>c.classList.remove('sel'));
    tlc.setPointerCapture(e.pointerId);syncEdit();e.preventDefault();
  } else {
    const clip=e.target.closest('.clip');
    if(clip){
      const r=rows[+clip.dataset.id];if(!r)return;
      if(merge){mergePick(+clip.dataset.id);e.preventDefault();return}
      sel=r;
      tlc.querySelectorAll('.clip.sel').forEach(c=>c.classList.remove('sel'));
      clip.classList.add('sel');
      drag={mode:e.target.dataset.mode||'move',r,x0:e.clientX,i0:r.i,o0:r.o,clip};
      tlc.setPointerCapture(e.pointerId);syncEdit();e.preventDefault();
    } else if(e.target.closest('#ruler')){
      scrubbing=true;tlc.setPointerCapture(e.pointerId);e.preventDefault();
      aud.currentTime=timeAtX(e.clientX);drawPreview(aud.currentTime);
    } else {
      pan={x0:e.clientX,s0:tlwrap.scrollLeft,moved:false};
      tlc.setPointerCapture(e.pointerId);e.preventDefault();
    }
  }
});
tlc.addEventListener('pointermove',e=>{
  if(drag){
    const dx=(e.clientX-drag.x0)/pps;
    if(drag.mode==='joint'){
      const t=+clamp(drag.t0+dx,drag.lo,drag.hi).toFixed(2);
      drag.a.o=t;drag.b.i=t;syncSO(drag.a);syncSO(drag.b);
      updateClipDOM(drag.a);updateClipDOM(drag.b);
      const j=tlc.querySelector('.joint[data-k="'+drag.jk+'"]');if(j)j.style.left=(t*pps)+'px';
      drawPreview(aud.currentTime);
    } else {
      const r=drag.r,k=rows.indexOf(r);
      const [lo,hi]=(mode==='three')?bounds(k):[0,DUR];
      if(drag.mode==='move'){
        const len=drag.o0-drag.i0;
        r.i=+clamp(drag.i0+dx,lo,Math.max(lo,hi-len)).toFixed(2);
        r.o=+(r.i+len).toFixed(2);
      }
      else if(drag.mode==='l')r.i=+clamp(drag.i0+dx,lo,drag.o0-0.15).toFixed(2);
      else if(drag.mode==='r')r.o=+clamp(drag.o0+dx,drag.i0+0.15,hi).toFixed(2);
      syncSO(r);updateClipDOM(r);syncEdit();drawPreview(aud.currentTime);
    }
  } else if(pan){
    const dx=e.clientX-pan.x0;
    if(Math.abs(dx)>3){pan.moved=true;autoFollow=false}
    tlwrap.scrollLeft=clamp(pan.s0-dx,0,Math.max(0,DUR*pps+40-tlwrap.clientWidth));
    drawMini();
  } else if(scrubbing){
    aud.currentTime=timeAtX(e.clientX);drawPreview(aud.currentTime);
  }
});
function endPointer(){
  if(drag){
    drag=null;sortRows();drawClips();syncEdit();validate();drawPreview(aud.currentTime);
    pushHist();
  }
  pan=null;scrubbing=false;
}
tlc.addEventListener('pointerup',endPointer);
tlc.addEventListener('pointercancel',endPointer);

/* 整曲导航：跳转播放头 */
let miniDrag=false;
function miniSeek(e){const r=$('mini').getBoundingClientRect();aud.currentTime=clamp((e.clientX-r.left)/r.width*DUR,0,DUR);followNow()}
$('mini').addEventListener('pointerdown',e=>{miniDrag=true;$('mini').setPointerCapture(e.pointerId);miniSeek(e);e.preventDefault()});
$('mini').addEventListener('pointermove',e=>{if(miniDrag)miniSeek(e)});
$('mini').addEventListener('pointerup',()=>miniDrag=false);
$('mini').addEventListener('pointercancel',()=>miniDrag=false);

$('play').onclick=()=>{if(aud.paused){autoFollow=true;aud.play()}else aud.pause()};
aud.addEventListener('play',()=>$('play').textContent='❚❚');
aud.addEventListener('pause',()=>$('play').textContent='▶');
aud.addEventListener('seeked',()=>drawPreview(aud.currentTime));
let last=-1;
function tick(){const t=aud.currentTime;if(!aud.paused){if(Math.abs(t-last)>0.01){drawPreview(t);last=t}}requestAnimationFrame(tick)}
requestAnimationFrame(tick);
tlwrap.addEventListener('scroll',drawMini);

$('ezh').oninput=e=>{if(sel){sel.zh=e.target.value;drawClips();drawPreview(aud.currentTime)}};
$('een').oninput=e=>{if(sel){sel.en=e.target.value;drawPreview(aud.currentTime)}};
$('ezh').onchange=pushHist;
$('een').onchange=pushHist;
$('ei').onchange=e=>{
  if(!sel)return;const v=parseFloat(e.target.value);if(isNaN(v))return;
  const k=rows.indexOf(sel),[lo,hi]=(mode==='three')?bounds(k):[0,DUR];
  sel.i=+clamp(v,lo,Math.max(lo,Math.min(hi,sel.o)-0.15)).toFixed(2);
  if(sel.o<=sel.i)sel.o=+(sel.i+0.3).toFixed(2);
  syncSO(sel);sortRows();drawClips();syncEdit();pushHist();
};
$('eo').onchange=e=>{
  if(!sel)return;const v=parseFloat(e.target.value);if(isNaN(v))return;
  const k=rows.indexOf(sel),[lo,hi]=(mode==='three')?bounds(k):[0,DUR];
  sel.o=+clamp(v,Math.max(lo,sel.i+0.15),hi).toFixed(2);
  syncSO(sel);drawClips();syncEdit();pushHist();
};
$('playSel').onclick=()=>{if(sel){autoFollow=true;aud.currentTime=sel.i;aud.play()}};
$('setI').onclick=()=>{
  if(!sel)return;const k=rows.indexOf(sel),[lo,hi]=(mode==='three')?bounds(k):[0,DUR];
  sel.i=+clamp(aud.currentTime,lo,sel.o-0.15).toFixed(2);syncSO(sel);
  sortRows();drawClips();syncEdit();pushHist();toast('起点 '+fmt(sel.i));
};
$('setO').onclick=()=>{
  if(!sel)return;const k=rows.indexOf(sel),[lo,hi]=(mode==='three')?bounds(k):[0,DUR];
  sel.o=+clamp(aud.currentTime,sel.i+0.15,hi).toFixed(2);syncSO(sel);
  drawClips();syncEdit();pushHist();toast('终点 '+fmt(sel.o));
};
$('split').onclick=()=>{
  if(!sel)return;const t=aud.currentTime;
  if(!(sel.i+0.3<t&&t<sel.o-0.3)){toast('先把播放头移到本行中间');return}
  const b=JSON.parse(JSON.stringify(sel));b.i=+t.toFixed(2);b.o=sel.o;syncSO(b);
  sel.o=+t.toFixed(2);syncSO(sel);rows.push(b);sortRows();sel=b;drawClips();syncEdit();pushHist();toast('已在 '+fmt(t)+' 切开');
};
$('delSel').onclick=()=>{if(sel){const k=rows.indexOf(sel);rows.splice(k,1);sel=rows[Math.min(k,rows.length-1)]||null;drawClips();syncEdit();validate();pushHist();toast('已删除')}};
function exportJson(){
  const txt=JSON.stringify(exportRows(),null,1);
  const blob=new Blob([txt],{type:'application/json;charset=utf-8'});
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='rows.json';a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),2000);
}
$('copy').onclick=()=>{
  const txt=JSON.stringify(exportRows(),null,1);
  if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(txt).then(()=>toast('已复制 JSON，粘回给我即可')).catch(exportJson);
  else exportJson();
};
const srcbox=$('src');
D.source.forEach(sec=>{
  const h=document.createElement('div');h.style.cssText='color:var(--acc);font-weight:700;margin-top:10px';h.textContent=sec.label;srcbox.appendChild(h);
  sec.lines.forEach(l=>{const d=document.createElement('div');d.className='srcrow';d.innerHTML='<b>'+l.k+'</b>'+esc(l.zh)+'<span class="en">'+esc(l.en)+'</span>';srcbox.appendChild(d)});
});
document.addEventListener('keydown',e=>{if(e.target.tagName==='INPUT')return;if(e.code==='Space'){e.preventDefault();$('play').click()}});
rebuild();hist=[snap()];hpos=0;updHist();
</script>
</body>
</html>
'''
html = html.replace('__PAYLOAD__', payload).replace('__AUDIO__', AUDIO_B64)
out = os.path.join(ROOT, '歌词时间轴编辑器.html')
open(out, 'w', encoding='utf-8').write(html)
print(out, len(html), 'bytes')
