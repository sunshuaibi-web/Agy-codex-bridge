import {fixture} from "./fixture.mjs";
const $=s=>document.querySelector(s),frame=$("iframe");
let current=1,activate,zh=false,f;
const words={
 "Try a review":"试用","Install":"安装","Switch agents.":"换个助手，","Keep the context.":"接着聊。",
 "Ask Codex for a second opinion inside Antigravity. Read the reply, change the next turn’s effort and follow up without pasting the whole conversation again.":"在 Antigravity 里请 Codex 独立复核。读完答复，调高下一轮思考强度，沿原线程追问，省去来回复制上下文。",
 "Try a handoff":"试一次交接","Install on Windows ↗":"Windows 安装 ↗","Local demo　 /　 Read-only by default　 /　 MIT":"本地演示　 /　 默认只读　 /　 MIT",
 "01　/　THE WATCHDOG":"01　/　空闲看门狗","Two minutes in.":"两分钟后，","Still running.":"任务还在跑。",
 "At 120 seconds, get a job ID and keep watching the reply. Each new event resets the 300-second idle timer. A separate one-hour limit still applies.":"等待 120 秒后，凭任务 ID 继续查看进度。每次活跃事件都重置 300 秒空闲计时。默认一小时的总时限依然有效。",
 "ELAPSED　 /　 DEMO":"已用时间　 /　 演示","Idle budget":"空闲余量","Explore the panel ↓":"体验面板 ↓",
 "DEMO　 /　 IMMEDIATE DISPATCH":"模拟　 /　 立即派发","Dispatch":"派发","Return job ID":"返回任务 ID","New activity":"新活动","Idle stop":"空闲中止",
 "Request dispatched":"已派发","Background handoff":"转入后台","Activity resets idle":"重置空闲计时","Idle stop · partial text kept":"保留已收正文",
 "Jump to handoff":"跳到交接","Send heartbeat":"模拟心跳","Simulate silence":"模拟静默","Replay demo":"重新演示",
 "02　/　THE HANDOFF":"02　/　交接复核","Local demo · sample data":"本地演示 · 虚构数据",
 "One review.":"一次复核，","Three moves.":"三个动作。","Follow the same retry bug from question to test. The demo changes only the sample sidebar above.":"从重试问题到回归测试。下列操作只影响上方的示例侧栏。",
 "Read the original question":"查看原问题","Stage a deeper review":"调高思考强度","Inspect the regression test":"查看回归测试","Try a step. No accounts or API calls needed.":"点击试用，无需登录或调用 API。",
 "Question · How do we test that a retry never enqueues twice?":"问题 · 如何确认重试只入队一次？","Draft staged · press ✓ in the sidebar to save.":"草稿已更新，点击侧栏 ✓ 保存。","Check · the same request ID must return the same job.":"核对 · 相同请求标识应返回相同任务。",
 "Start with a dry run.":"先预览安装。","From the cloned repo in Windows PowerShell, preview the changes. Requires Python 3.11+, Codex and Antigravity with MCP Apps. Sign in to both clients first.":"在 Windows PowerShell 进入克隆的仓库，先预览修改。需 Python 3.11+、Codex 和支持 MCP Apps 的 Antigravity，请先登录两端。",
 "Back to top ↑":"回到顶部 ↑","Copy preview command":"复制预览命令","Copied":"已复制","Select the first line to copy":"请选择首行复制","Restoring the sample. Select the step again.":"正在恢复示例，请再次点击。"
}
function tr(s){return zh?s.replace(s.trim(),words[s.trim()]||s.trim()):s}
const params=new URLSearchParams(location.search)
let dark=params.has("theme")?params.get("theme")==="dark":matchMedia("(prefers-color-scheme:dark)").matches
function paint(){
 const theme=dark?"dark":"light"
 document.body.classList.toggle("night",dark)
 document.body.dataset.theme=theme
 const root=frame.contentDocument?.documentElement
 if(root){root.dataset.theme=theme;root.style.colorScheme=theme}
 $("#theme").setAttribute("aria-pressed",dark)
}
$("#theme").onclick=()=>{dark=!dark;paint()}
window.addEventListener("message",e=>{
 if(e.source!==frame.contentWindow || e.data?.id==null)return
 const {method,id,params:p}=e.data
 let result
 if(method==="ui/initialize")result={protocolVersion:p.protocolVersion,hostInfo:{name:"Offline",version:"1"},hostCapabilities:{serverTools:{}},hostContext:{theme:dark?"dark":"light"}}
 else if(method==="tools/call")result={structuredContent:f.respond(p.name,p.arguments),content:[]}
 else return
 e.source.postMessage({jsonrpc:"2.0",id,result},"*")
})
function reset(){
 f=fixture()
 const {events}=f.data
 events.splice(0,2)
 events.forEach((e,i)=>e.seq=i+1)
 events[0].body="重试后如何验证只入队一次？"
 events.at(-1).body="## 复用原请求标识\n模拟回执丢失，验证重试只返回原任务。\n\n`assert retry.id == first.id`"
 frame.dataset.ready=""
 frame.onload=()=>{
  const d=frame.contentDocument
  // :focus-within does not always propagate across the srcdoc boundary.
  const syncFocus=()=>frame.parentElement.classList.toggle("frame-focus",d.hasFocus())
  frame.contentWindow.addEventListener("focus",syncFocus)
  frame.contentWindow.addEventListener("blur",syncFocus)
  syncFocus()
  paint()
  const fit=()=>{
   if(!d.querySelector(".cardhead"))return
   frame.style.height=Math.ceil(d.querySelector("main").getBoundingClientRect().height)+"px"
   frame.dataset.ready="yes"
  }
  new ResizeObserver(fit).observe(d.querySelector("main"))
  fit()
 }
 frame.srcdoc=window.samplePanel.replace("</style>",".panel{min-height:0}body{overflow-x:hidden}</style>")
}
paint()
reset()
let art=$('.art')
function svg(view,txt){art.innerHTML='<svg aria-hidden="true" viewBox="'+view+'" xmlns="http://www.w3.org/2000/svg">'+txt+'</svg>'}
{
 let s='<defs><linearGradient id="ink"><stop stop-color="#e9ddff" stop-opacity=".1"/><stop offset=".22" stop-color="#9b83ff"/><stop offset=".44" stop-color="#7250ee"/><stop offset=".65" stop-color="#d7c4ff"/><stop offset=".83" stop-color="#8462f7"/><stop offset="1" stop-color="#bfaaff"/></linearGradient><linearGradient id="warm"><stop stop-color="#feb7bc" stop-opacity="0"/><stop offset=".65" stop-color="#f8e3fc"/><stop offset="1" stop-color="#ff9567"/></linearGradient><radialGradient id="mist"><stop stop-color="#b492ff" stop-opacity=".54"/><stop offset="1" stop-color="#d9ceff" stop-opacity="0"/></radialGradient></defs><ellipse cx="1070" cy="354" rx="580" ry="440" fill="url(#mist)"/>'
 for(let i=0;i<114;i++){
  let j=i/113
  s+='<path fill="none" stroke="url(#ink)" opacity="'+(.22+.39*(1-j))+'" stroke-width="1.28" d="M-60 '+(610+64*j)+' C370 '+(660-173*j)+' 599 '+(675+92*j)+' 821 '+(337-178*j)+' S1199 '+(410+255*j)+' 1570 '+(18+175*j)+'"/>'
 }
 for(let i=0;i<56;i++){
 let j=i/55
 s+='<path fill="none" stroke="url(#warm)" opacity=".66" stroke-width="1.14" d="M538 '+(637-37*j)+' Q765 '+(626-49*j)+' 902 '+(398+95*j)+' T1544 '+(226+141*j)+'"/>'
 }
 svg('0 0 1510 680',s)
}
{
 art=$('.clock .art')
 let s='<defs><radialGradient id="orb"><stop offset="0.4" stop-color="#181429"/><stop offset=".70" stop-color="#251b3f"/><stop offset=".88" stop-color="#584280"/><stop offset=".965" stop-color="#bda6ff"/><stop offset="1" stop-color="#7962d9"/></radialGradient><radialGradient id="veil"><stop stop-color="#56477b" stop-opacity=".6"/><stop offset="1" stop-color="#42336e" stop-opacity="0"/></radialGradient><linearGradient id="tick"><stop stop-color="#a991ff"/><stop offset="1" stop-color="#ffbb8b"/></linearGradient></defs><circle cx="280" cy="280" r="370" fill="url(#veil)"/><circle cx="280" cy="280" r="233" stroke="#ccbaff" stroke-opacity=".2" fill="none"/>'
 for(let i=0;i<180;i++)s+='<path transform="rotate('+i*2+' 280 280)" d="M280 56v'+(i%15===0?19:i%5===0?12:6)+'" stroke="'+(i%15===0?'#e3dafa':'#bfa7fe85')+'" stroke-width="'+(i%15===0?2:1)+'"/>'
 s+='<circle cx="280" cy="280" r="170" fill="url(#orb)"/>'
 for(let i=0;i<85;i++){
 const t=i/84,r=144+45*t
 s+='<ellipse cx="280" cy="280" rx="'+r+'" ry="'+(179-t*25)+'" transform="rotate('+(t*154-38)+' 280 280)" fill="none" stroke="'+(i%7===0?'#fde0c5':'#ede1ff')+'" stroke-opacity="'+(.28-.23*t)+'" stroke-width=".78"/>'
 }
 s+='<circle cx="280" cy="280" r="233" stroke="url(#tick)" stroke-width="3" fill="none" pathLength="100" stroke-dasharray="33.33 100" transform="rotate(-90 280 280)" id="run"/><g id="hand" transform="rotate(120 280 280)"><circle cx="280" cy="47" r="12" fill="#ffd5a8" fill-opacity=".16"/><circle cx="280" cy="47" r="5" fill="#ffdbb5" stroke="#fff"/></g>'
 svg('0 0 560 560',s)
 const steps=[['00:00','Request dispatched','05:00'],['02:00','Background handoff','03:00'],['03:32','Activity resets idle','05:00'],['08:32','Idle stop · partial text kept','00:00']]
 const points=[...document.querySelectorAll('.moments button')]
 function step(i){
 current=i; $(".clock").classList.toggle("after120", i===1); const v=steps[i]
 $('.read strong').textContent=v[0];$('.read span').textContent=tr(v[1]);$('#remaining').textContent=tr('Idle budget')+'　 '+v[2]
 $('#hand').style.transform='rotate('+i*120+'deg)';$('#run').style.strokeDasharray=i*100/3+' 100'
 points.forEach((b,k)=>{b.classList.toggle('on',i===k);b.setAttribute('aria-pressed',i===k)})
 $('.progress').style.setProperty('--v',i/3)
 $('#beat').firstChild.textContent=tr(['Jump to handoff ','Send heartbeat ','Simulate silence ','Replay demo '][i])
 $('#beat').onclick=()=>step((i+1)%4)
 }
 $('#hand').style.transformOrigin='280px 280px';$('#hand').style.transition='transform .65s cubic-bezier(.2,.85,.3,1)';$('#run').style.transition='stroke-dasharray .65s cubic-bezier(.2,.85,.3,1)'
 points.forEach((el,i)=>el.onclick=()=>step(i));activate=step;step(1)
}
$('#setup').innerHTML='<div><h2>Start with a dry run.</h2><p>From the cloned repo in Windows PowerShell, preview the changes. Requires Python 3.11+, Codex and Antigravity with MCP Apps. Sign in to both clients first.</p></div><div class="code"><div>PowerShell <button>Copy preview command</button></div><pre>.\\install.ps1 -DryRun\n.\\install.ps1\npython doctor.py</pre></div>'
$('.code button').onclick=async e=>{try{await navigator.clipboard.writeText('.\\install.ps1 -DryRun');e.target.textContent=tr('Copied')}catch{const r=document.createRange();r.selectNodeContents($('pre'));getSelection().removeAllRanges();getSelection().addRange(r);e.target.textContent=tr('Select the first line to copy')}}
document.querySelectorAll('[data-act]').forEach(button=>button.onclick=()=>{
 const d=frame.contentDocument,k=button.dataset.act
 if(!frame.dataset.ready)return
 d.querySelector('#chatTab').click()
 const first=d.querySelector('#topic')
 if(first.textContent!=='重试策略审阅'){reset();$('.note').textContent=tr('Restoring the sample. Select the step again.');return}
 d.querySelector('#collapseAll').click()
 if(k==='level'){d.querySelectorAll('.tick')[3].click();frame.contentWindow.scrollTo(0,0)}
 else {
 const article=k==='reply'?d.querySelector('article.cx'):[...d.querySelectorAll('article.ag')].at(-1)
 if(article&&!article.classList.contains('open'))article.querySelector('.toggle').click()
 setTimeout(()=>frame.contentWindow.scrollTo(0,article?.getBoundingClientRect().top+frame.contentWindow.scrollY-40||0),270)
 }
 $('.note').textContent=tr({ask:'Question · How do we test that a retry never enqueues twice?',level:'Draft staged · press ✓ in the sidebar to save.',reply:'Check · the same request ID must return the same job.'}[k])
 frame.scrollIntoView({block:'center'})
})


const nodes=[]
const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT)
for(let n; n=walker.nextNode();)if(words[n.data.trim()]&&!n.parentElement.closest(".stage .read,#beat,#remaining"))nodes.push([n,n.data])
function language(){
 document.documentElement.lang=zh?"zh-CN":"en"
 $("#lang").textContent=zh?"EN":"中文"
 for(const [n,en] of nodes)n.data=tr(en)
 activate(current)
 $(".note").textContent=tr("Try a step. No accounts or API calls needed.")
 $(".code button").textContent=tr("Copy preview command")
}
$("#lang").onclick=()=>{zh=!zh;language()}
zh=params.get("lang")==="zh"
language()

function ambientDust() {
  const watch = $(".clock"),
    reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const areas = [".spread", ".stage"].map((s, k) => {
    const area = $(s),
      c = document.createElement("canvas");
    c.className = "dustfield";
    c.ariaHidden = "true";
    area.append(c);
    const ctx = c.getContext("2d");
    if (!ctx) return { area, visible: false, paint() {} };
    let z = 91 + 421 * k;
    const rnd = () => (z = (z * 16807) % 2147483647) / 2147483647;
    const field = Array.from({ length: k ? 109 : 142 }, (_, i) => [
      rnd(),
      rnd(),
      rnd() * 1.05 + 0.4,
      rnd() * 6,
      i % 5 === 0,
    ]);
    function size() {
      const w = c.clientWidth,
        h = c.clientHeight,
        scale = Math.min(devicePixelRatio, 1.35);
      c.width = Math.round(w * scale);
      c.height = Math.round(h * scale);
      ctx.setTransform(scale, 0, 0, scale, 0, 0);
    }
    new ResizeObserver(size).observe(area);
    size();
    return {
      area,
      visible: false,
      paint(t) {
        const w = c.clientWidth,
          h = c.clientHeight,
          night = document.body.classList.contains("night");
        ctx.clearRect(0, 0, w, h);
        for (const [u, v, r, a, warm] of field) {
          const x = w * u + Math.sin(a + t * 0.00031) * 6,
            y = h * v + Math.cos(a + t * 0.00029) * 9;
          ctx.fillStyle = warm ? (night ? "#ffd1a3" : "#c1672c") : night ? "#d7c7ff" : "#6033bc";
          ctx.globalAlpha = (night ? 0.62 : 0.46) + Math.sin(t * 0.0011 + a) * 0.29;
          ctx.beginPath();
          ctx.arc(x, y, r, 0, Math.PI * 2);
          ctx.fill();
          if (r > 1.28) {
            ctx.globalAlpha *= 0.5;
            ctx.fillRect(x - 4, y - 0.4, 8, 0.8);
            ctx.fillRect(x - 0.4, y - 4, 0.8, 8);
          }
        }
      },
    };
  });
  let id = 0,
    last = 0;
  function draw(t) {
    if (t - last > 48) {
      for (const a of areas) if (a.visible) a.paint(t);
      last = t;
    }
    id = requestAnimationFrame(draw);
  }
  function refresh() {
    cancelAnimationFrame(id);
    id = 0;
    const pause = document.hidden || reduce.matches;
    document.body.classList.toggle("inactive", pause);
    watch.classList.toggle("out", !areas[1].visible);

    if (!pause && areas.some((a) => a.visible)) id = requestAnimationFrame(draw);
  }
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) areas.find((a) => a.area === e.target).visible = e.isIntersecting;
    refresh();
  });
  areas.forEach((a) => io.observe(a.area));
  document.addEventListener("visibilitychange", refresh);
  reduce.addEventListener("change", refresh);
  refresh();
}
ambientDust();
