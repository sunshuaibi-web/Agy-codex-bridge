import {App,applyDocumentTheme,applyHostStyleVariables} from "@modelcontextprotocol/ext-apps";

const app=new App({name:"双 Agent 实时对话",version:"2.1.0"},{});
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{
  const n=document.createElement(tag);
  if(text!=null)n.textContent=text;
  if(cls)n.className=cls;
  return n;
};

const paths={
  renameTopic:"M14 5l5 5M4 20l4-1L21 6l-4-4L4 15z",
  delTopic:"M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7",
  applyConfig:"M5 12l4.5 4.5L19 7",
  autoConfig:"M3 10a9 9 0 1 1 2 8M3 4v6h6",
  refreshModels:"M20 10a8 8 0 0 0-14-3L4 10m0-6v6h6m-6 4a8 8 0 0 0 14 3l2-3m0 6v-6h-6",
  down:"M5 9l7 7 7-7",copy:"M8 8h12v13H8zM4 16V3h12"
};
function icon(id,size=17){
  const ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),path=document.createElementNS(ns,"path");
  for(const [k,v] of Object.entries({width:size,height:size,viewBox:"0 0 24 24",fill:"none",stroke:"currentColor","stroke-width":1.5,"stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":"true"}))svg.setAttribute(k,v);
  path.setAttribute("d",paths[id]);
  svg.append(path);
  return svg;
}
function iconButton(id,title){
  const b=$(id);
  b.title=title;
  b.setAttribute("aria-label",title);
  b.replaceChildren(icon(id));
}
iconButton("renameTopic","改名");
iconButton("delTopic","删除主题");
iconButton("applyConfig","应用到下轮");
iconButton("autoConfig","恢复自动");
iconButton("refreshModels","刷新模型目录");
document.querySelector("nav").onkeydown=e=>{
  if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
  e.preventDefault();
  const next=e.key==="Home"?false:e.key==="End"?true:e.target.id==="chatTab";
  tab(next,true);
  $(next?"wakeTab":"chatTab").focus();
};

let topic="",cursor=0,generation=0,force=false,busy=false,snapshot=null,userChoseTab=false;
let windowId="",lastActiveJobId="",manualPicked=false;
let delArmId="",delTimer=null;
const bubbles=new Map();
const jobPhases=new Map();
const limitFailedJobs=new Set();

const labels={
  waiting:"待重置",dispatching:"投递中",queued:"已排队",running:"运行中",
  completed:"已完成",failed:"失败",needs_check:"待核对",cancelled:"已取消",
  stopping:"正在停止",superseded:"已有后续轮次"
};

function theme(context){
  const root=document.documentElement;
  root.classList.add("theme-change");
  requestAnimationFrame(()=>requestAnimationFrame(()=>root.classList.remove("theme-change")));
  if(context?.theme){
    applyDocumentTheme(context.theme);
    document.documentElement.style.colorScheme=context.theme;
  }
  if(context?.styles?.variables)applyHostStyleVariables(context.styles.variables);
}

function tab(wake,manual=false){
  if(manual)userChoseTab=true;
  $("chatTab").tabIndex=wake?-1:0;
  $("wakeTab").tabIndex=wake?0:-1;
  $("chat").hidden=wake;
  $("wake").hidden=!wake;
  $("chatTab").setAttribute("aria-selected",String(!wake));
  $("wakeTab").setAttribute("aria-selected",String(wake));
}

async function call(name,args){
  const result=await app.callServerTool({name,arguments:args});
  if(result.isError)throw Error(result.content?.[0]?.text||"请求失败");
  return result.structuredContent||JSON.parse(result.content[0].text);
}

function button(text,callback,cls=""){
  const b=el("button",text,cls);
  b.onclick=callback;
  return b;
}

async function action(name,payload={}){
  if(busy)return;
  busy=true;
  try{
    const r=await call("panel_action",{action:name,payload});
    $("feedback").textContent=({
      skipped:"当前已有活跃 5h 窗口或额度未知，已自动跳过",
      already_checked:"今日已检查过预热",
      completed:"预热已完成",
      failed:"预热执行失败"
    })[r.status]||"已更新";
    if(name!=="settings")force=true;
  }catch(e){
    $("feedback").textContent=e.message;
  }finally{
    busy=false;
  }
}

function options(select,items,selected){
  const signature=JSON.stringify(items);
  if(select.dataset.signature!==signature){
    select.replaceChildren(...items.map(([id,title])=>new Option(title,id)));
    select.dataset.signature=signature;
  }
  if(selected!=null)select.value=selected;
}

let draft=false, saving=false;
function renderConfig(data){
  const list=data.models?.models||[];
  const current=data.topics.find(t=>String(t.id)===topic);
  if(!draft){
    options($("model"),list.length?list.map(m=>[m.id,m.displayName||m.id]):[["","加载模型目录…"]],list.length?current?.effective_model:"");
    renderEffort(current?.effective_effort);
  }
  $("applyConfig").disabled=saving||!topic||!list.length||!$("effort").value;
  $("autoConfig").disabled=saving||!current?.pinned;
}
function renderEffort(preferred){
  const model=snapshot?.models?.models?.find(m=>m.id===$("model").value);
  const efforts=model?.supportedReasoningEfforts||[];
  options($("effort"),efforts.map(x=>[x,x]),efforts.includes(preferred)?preferred:model?.defaultReasoningEffort);
}
$("model").onchange=()=>{draft=true;renderEffort($("effort").value);};
$("effort").onchange=()=>{draft=true;};
async function saveConfig(auto){
  if(saving||!topic)return;
  const gen=generation;
  const previous=snapshot.topics.find(t=>String(t.id)===topic)?.effective_model;
  const payload={conversation_id:Number(topic)};
  if(!auto)Object.assign(payload,{model:$("model").value,effort:$("effort").value});
  saving=true;
  renderConfig(snapshot);
  try{
    const result=await call("panel_action",{action:"set_topic_config",payload});
    if(gen!==generation)return;
    generation++;
    draft=false;
    $("feedback").textContent=`已保存，下轮使用 ${result.model||"默认"} · ${result.effort||"默认"}。本次设置未发起模型调用。`+
      (previous&&result.model&&previous!==result.model?"下轮可能增加未缓存输入。":"");
  }catch(e){
    if(gen===generation)$("feedback").textContent=e.message;
  }finally{saving=false;}
}
$("applyConfig").onclick=()=>saveConfig(false);
$("autoConfig").onclick=()=>saveConfig(true);
$("refreshModels").onclick=async()=>{
  if(saving)return;
  saving=true;
  $("refreshModels").disabled=true;
  $("feedback").textContent="正在同步最新 Codex 模型目录…";
  try{
    const payload=topic?{conversation_id:Number(topic)}:{};
    const r=await call("panel_action",{action:"refresh_models",payload});
    const names=r.models||[];
    $("feedback").textContent=names.length?`已同步最新模型目录（共 ${names.length} 个，最新：${names[0]}）`:"未获取到可用模型";
  }catch(e){
    $("feedback").textContent=e.message;
  }finally{
    saving=false;
    $("refreshModels").disabled=false;
  }
};

function formatTime(ts){
  if(!ts)return "";
  return new Date(ts*1000).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit",second:"2-digit"});
}

function quota(){
  if(!snapshot)return;
  const q=snapshot.quota||{};
  const now=Date.now()/1000;
  ["5h","7d"].forEach((key,index)=>{
    const box=$("quota").children[index]||el("section");
    const w=q[key];
    const remain=w?Math.max(0,Math.round(100-w.used)):null;
    const head=el("div",null,"qhead");
    head.append(el("strong",key+" 额度"),el("strong",remain!=null?`剩余 ${remain}%`:"未知"));
    let bar=$(key+"-meter");
    if(!bar){
      bar=el("span",null,"meter");
      bar.id=key+"-meter";
      bar.append(el("i"));
      bar.setAttribute("aria-hidden","true");
    }
    bar.toggleAttribute("data-low",remain!=null&&remain<=10);
    bar.firstChild.style.transform="scaleX("+((remain??0)/100)+")";
    let label="重置时间未知";
    if(key==="5h"&&w&&w.used===0&&(!w.reset||w.reset-now>=17880)){
      label="当前空闲（尚未开启 5h 窗口）";
    }else if(w?.reset){
      const seconds=Math.max(0,Math.ceil(w.reset-now));
      const d=Math.floor(seconds/86400);
      const h=Math.floor(seconds%86400/3600);
      const m=Math.floor(seconds%3600/60);
      const s=seconds%60;
      label=(d?`${d}天 `:"")+`${h}时 ${m}分 ${s}秒后重置`;
      box.title="预计重置："+new Date(w.reset*1000).toLocaleString();
    }
    if(!box.isConnected){
      box.append(head,bar,el("small",label));
      $("quota").append(box);
    }else{
      box.firstChild.replaceWith(head);
      box.lastChild.textContent=label;
      if(!w?.reset)box.removeAttribute("title");
    }
  });
  const err=snapshot.quota_error;
  $("qerr").hidden=!err;
  $("qerr").textContent=err?`额度刷新提示：${err}`:"";
}

function shortCwd(cwd){
  if(!cwd)return "";
  const parts=String(cwd).replace(/[\\/]+$/,"").split(/[\\/]/).filter(Boolean);
  return parts[parts.length-1]||cwd;
}

function closeRename(){
  $("renameRow").hidden=true;
  $("renameInput").value="";
}

function switchTopic(nextId,isManual=false){
  const next=nextId!=null&&Number(nextId)>=0?String(nextId):"";
  if(next===topic&&!isManual)return;
  topic=next;
  if(isManual)manualPicked=true;
  draft=false;
  closeRename();
  $("applyConfig").disabled=$("autoConfig").disabled=true;
  generation++;
  cursor=0;
  resetTopicView();
}

function disarmDelete(){
  delArmId="";
  if(delTimer){clearTimeout(delTimer);delTimer=null}
  const b=$("delTopic");
  if(b){iconButton("delTopic","删除主题");b.classList.remove("danger")}
}

function resetTopicView(){
  disarmDelete();
  bubbles.clear();
  jobPhases.clear();
  limitFailedJobs.clear();
  $("messageCount").textContent="0 条消息";
  $("messages").replaceChildren();
  $("active").replaceChildren();
}

function previewText(text){
  return text.slice(0,1000)
    .replace(/^```[^\n]*|^[ \t]*#{1,6}\s+|^[ \t]*[>*+-]\s+|^[ \t:|-]{3,}$/gm," ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g,"$1")
    .replace(/<\/?[A-Za-z][^>\n]*>/g,"")
    .replace(/\*\*|__|`+|\|/g," ").replace(/\s+/g," ").trim();
}

function inline(node,text){
  // Only these two inline formats produce elements. Raw HTML stays text.
  let offset=0;
  for(const m of text.matchAll(/`([^`\n]+)`|\*\*([^*\n]+)\*\*/g)){
    node.append(text.slice(offset,m.index),el(m[1]?"code":"strong",m[1]??m[2]));
    offset=m.index+m[0].length;
  }
  node.append(text.slice(offset));
  return node;
}

function codeBlock(language,source){
  const box=el("div",null,"code");
  const head=el("div",null,"code-head");
  let timer;
  const swap=el("span",null,"swap"),label=el("span","复制");
  swap.append(icon("copy",15),icon("applyConfig",15));
  label.setAttribute("aria-live","polite");
  const copy=button("",async()=>{
    let ok=false;
    try{
      await navigator.clipboard.writeText(source);
      ok=true;
    }catch{
      const range=document.createRange();
      range.selectNodeContents(code);
      const selection=getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      try{ok=document.execCommand("copy")}catch{}
    }
    copy.classList.toggle("copied",ok);
    label.textContent=ok?"已复制":"已选中，请复制";
    clearTimeout(timer);
    timer=setTimeout(()=>{copy.classList.remove("copied");label.textContent="复制"},1800);
  });
  copy.append(swap,label);
  head.append(el("span",language||"代码"),copy);
  const code=el("code",source);
  const pre=el("pre");
  pre.append(code);
  box.append(head,pre);
  return box;
}

function cells(line){
  return line.trim().replace(/^\||\|$/g,"").split(/(?<!\\)\|/).map(x=>x.trim().replace(/\\\|/g,"|"));
}

function renderMarkdown(node,text){
  const fragment=document.createDocumentFragment();
  const lines=text.replace(/\r\n?/g,"\n").split("\n");
  let list=null;
  let paragraph=[];
  function flush(){
    if(paragraph.length)fragment.append(inline(el("p"),paragraph.join("\n")));
    paragraph=[];
  }
  for(let i=0;i<lines.length;i++){
    const line=lines[i];
    const bullet=line.match(/^\s*([-*+]|\d+\.)\s+(.+)/);
    if(bullet){
      flush();
      const tag=bullet[1].endsWith(".")?"ol":"ul";
      if(list?.localName!==tag){
        list=el(tag);
        if(tag==="ol")list.start=parseInt(bullet[1],10);
        fragment.append(list);
      }
      list.append(inline(el("li"),bullet[2]));
      continue;
    }
    list=null;
    const heading=line.match(/^(#{1,6})\s+(.+)/);
    if(!line.trim()||/^\s*---+\s*$/.test(line)){
      flush();
    }else if(line.trimStart().startsWith("```")){
      flush();
      const code=[];
      while(++i<lines.length&&!lines[i].trimStart().startsWith("```"))code.push(lines[i]);
      fragment.append(codeBlock(line.trim().slice(3).trim(),code.join("\n")));
    }else if(heading){
      flush();
      fragment.append(inline(el("h"+Math.min(4,heading[1].length+1)),heading[2]));
    }else if(/^>\s?/.test(line)){
      flush();
      fragment.append(inline(el("blockquote"),line.replace(/^>\s?/,"")));
    }else if(line.includes("|")&&lines[i+1]?.includes("|")&&cells(lines[i+1]).every(x=>/^:?-{3,}:?$/.test(x))){
      flush();
      const wrap=el("div",null,"table-wrap");
      const table=el("table");
      function row(parent,tag,raw){
        const tr=el("tr");
        for(const value of cells(raw))tr.append(inline(el(tag),value));
        parent.append(tr);
      }
      const head=el("thead"), body=el("tbody");
      row(head,"th",line);
      i++;
      while(lines[i+1]?.includes("|"))row(body,"td",lines[++i]);
      table.append(head,body);
      wrap.append(table);
      fragment.append(wrap);
    }else{
      paragraph.push(line);
    }
  }
  flush();
  node.replaceChildren(fragment);
}

function updateCard(card,job){
  const live=job?.status==="running"&&card.kind==="delta";
  const open=card.manual??live;
  const model=job?.model||card.model||"未知";
  const effort=job?.effort||card.effort;
  const label=model+(effort?" · "+effort:card.direction==="agy_to_codex"?" · 未知":"");
  if(card.tag.textContent!==label){
    card.tag.textContent=label;
    card.tag.title=label;
  }
  card.node.classList.toggle("live",live);
  card.node.classList.toggle("open",open);
  card.toggle.setAttribute("aria-expanded",String(open));
  card.fold.inert=!open;
  card.toggle.lastChild.setAttribute("aria-hidden",String(open));
  if(card.dirty){
    card.count.textContent=Array.from(card.text).length.toLocaleString()+" 字";
    card.preview.textContent=previewText(card.text)||"…";
    card.dirty=false;
  }
  if(open&&card.rendered!==card.text){
    const scroller=card.content.querySelector("pre:last-child");
    const pos=scroller?.scrollLeft;
    renderMarkdown(card.content,card.text);
    if(pos)card.content.querySelector("pre:last-child")?.scrollTo(pos,0);
    card.rendered=card.text;
  }
}

function createCard(e){
  const node=el("article");
  node.dataset.author=e.author;
  node.dataset.job=e.job_id;
  node.dataset.kind=e.type;
  const card={node,jobId:e.job_id,direction:e.direction,model:e.model,effort:e.effort,
    text:"",tag:el("span",null,"model-tag"),count:el("span"),preview:el("span",null,"preview"),
    fold:el("div",null,"fold"),content:el("div",null,"markdown")};
  const head=el("span",null,"card-head");
  const stamp=el("time",formatTime(e.created));
  stamp.title=new Date(e.created*1000).toLocaleString();
  head.append(el("span",e.type==="error"?"异常":e.author,"role"),card.tag,card.count,stamp,icon("down",15));
  card.toggle=button("",()=>{
    card.manual=!node.classList.contains("open");
    updateCard(card,snapshot.jobs.find(j=>j.id===card.jobId));
  },"card-toggle");
  head.lastChild.classList.add("arrow");
  const summary=el("span",null,"summary"),clip=el("span");
  clip.append(card.preview);
  summary.append(clip);
  card.toggle.append(head,summary);
  const inner=el("div");
  inner.append(card.content);
  card.fold.id="body-"+bubbles.size;
  card.toggle.setAttribute("aria-controls",card.fold.id);
  card.fold.append(inner);
  node.append(card.toggle,card.fold);
  $("messages").append(node);
  return card;
}

function setAll(open){
  const jobs=new Map(snapshot.jobs.map(j=>[j.id,j]));
  for(const card of bubbles.values()){
    card.manual=open;
    updateCard(card,jobs.get(card.jobId));
  }
}
$("expandMessages").onclick=()=>setAll(true);
$("collapseAll").onclick=()=>setAll(false);

function renderMessages(data){
  const jobs=new Map(data.jobs.map(j=>[j.id,j]));
  const nearBottom=document.documentElement.scrollHeight-window.scrollY-window.innerHeight<100;
  const firstLoad=!bubbles.size;
  if(data.events.length)$("messages").querySelector(".empty")?.remove();
  let streaming=false;
  for(const e of data.events){
    if(e.type==="status"){
      jobPhases.set(e.job_id,e.body);
      continue;
    }
    if(e.type==="error"&&/usage.?limit/i.test(e.body||""))limitFailedJobs.add(e.job_id);
    const key=e.job_id+"/"+(["prompt","error"].includes(e.type)?e.type:e.item_id||"msg");
    if(!bubbles.has(key))bubbles.set(key,createCard(e));
    const card=bubbles.get(key);
    card.text=e.type==="delta"?card.text+e.body:e.body;
    card.kind=e.type;
    card.dirty=true;
    if(e.type==="delta"&&card.manual!==false&&jobs.get(e.job_id)?.status==="running")streaming=true;
  }
  for(const card of bubbles.values())updateCard(card,jobs.get(card.jobId));
  $("messageCount").textContent=bubbles.size+" 条消息";
  $("expandMessages").disabled=$("collapseAll").disabled=!bubbles.size;
  if(!bubbles.size)$("messages").replaceChildren(el("div","当前主题暂无对话记录。","empty"));
  if(nearBottom&&(firstLoad||streaming))window.scrollTo({top:document.documentElement.scrollHeight});
}

function progressLabel(j){
  const elapsed=Math.max(0,Math.floor(j.duration_sec||0));
  const age=j.last_event_ts?Math.max(0,Math.floor(Date.now()/1000-j.last_event_ts)):null;
  const phase=j.status==="running"?jobPhases.get(j.id)||"运行中":labels[j.status];
  const heartbeat=age===null||j.status!=="running"?"":age<10?" · 活跃":" · "+age+" 秒前有进展";
  return phase+heartbeat+" · "+Math.floor(elapsed/60)+":"+String(elapsed%60).padStart(2,"0");
}

function render(data){
  snapshot=data;
  quota();
  const h=$("health");
  h.textContent=data.daemon.online?"守护在线":"守护离线";
  h.title="预热"+(data.settings.warmup_enabled?`开(${data.settings.warmup_time})`:"关");
  h.className="badge "+(data.daemon.online?"ok":"warn");

  const topicItems=data.topics.length
    ? data.topics.map(t=>[String(t.id),`${t.display_name||t.topic} [${t.effective_model||"默认"} · ${t.effective_effort||"默认"}] · ${shortCwd(t.cwd)}`])
    : [["-1","暂无协作会话"]];
  options($("topic"),topicItems,String(data.conversation));
  topic=data.conversation<0?"":String(data.conversation);
  const currentTopicObj=data.topics.find(t=>String(t.id)===topic);
  $("topic").title=currentTopicObj
    ? `${currentTopicObj.display_name?currentTopicObj.display_name+" ("+currentTopicObj.topic+")":currentTopicObj.topic}\n${currentTopicObj.cwd}`
    : "";
  renderConfig(data);
  const hasActiveJob=data.jobs.some(j=>["running","queued","stopping"].includes(j.status));
  $("renameTopic").disabled=!topic;
  $("delTopic").disabled=!topic||hasActiveJob;
  if(delArmId&&delArmId!==topic)disarmDelete();

  // If panel was bound to an Antigravity window ID, lock onto its matching conversation as soon as it exists.
  if(windowId&&!manualPicked&&$("renameRow").hidden&&!draft){
    const matched=data.topics.find(t=>String(t.agy_conversation_id||"").toLowerCase()===windowId);
    if(matched&&String(matched.id)!==topic){
      switchTopic(String(matched.id),false);
      return;
    }
  }

  // Auto-follow when a brand-new active job starts on another conversation (unless panel is pinned to a window or user is editing).
  if(data.active_job_id&&data.active_job_id!==lastActiveJobId){
    lastActiveJobId=data.active_job_id;
    const targetConv=data.active_conversation>0?String(data.active_conversation):"";
    if(!windowId&&targetConv&&targetConv!==topic&&$("renameRow").hidden&&!draft){
      switchTopic(targetConv,false);
      $("feedback").textContent="检测到新活跃协作任务，已自动切换至对应会话";
      return;
    }
  }

  renderMessages(data);

  $("active").replaceChildren();
  for(const j of data.jobs){
    if(["running","queued","stopping"].includes(j.status)){
      const bar=el("div",null,"status-bar");
      const left=el("span");
      left.append(el("span","","dot"),document.createTextNode(progressLabel(j)));
      const stop=button("停止",()=>action("cancel_job",{job_id:j.id}));
      stop.disabled=j.status==="stopping";
      bar.append(left,stop);
      $("active").append(bar);
    }else{
      if(j.status==="failed"&&j.thread_id&&limitFailedJobs.has(j.id)){
        const bar=el("div",null,"status-bar");
        bar.append(el("span","检测到 5h 限额中断，可预约重置后按原权限自动续跑"),button("预约重置后续跑",()=>action("reserve",{thread_id:j.thread_id}),"primary"));
        $("active").append(bar);
      }
    }
  }

  for(const k of ["auto_detect_5h","ac_prevent_sleep","warmup_enabled"]){
    $(k).checked=Boolean(data.settings[k]);
  }
  if(document.activeElement!==$("warmup_time")){
    $("warmup_time").value=data.settings.warmup_time||"09:00";
  }

  const recentItems=data.recent.length
    ? data.recent.map(t=>[t.id,`${t.title||"未命名会话"} · ${t.cwd}`])
    : [["","暂无最近 Codex 会话"]];
  options($("recent"),recentItems,$("recent").value||recentItems[0]?.[0]);
  $("reserve").disabled=!data.recent.length;

  $("queue").replaceChildren();
  if(!data.wakeups.length){
    $("queue").append(el("div","暂无待续跑任务","empty"));
  }
  for(const w of data.wakeups){
    const box=el("div",null,"queue");
    const top=el("div",null,"meta");
    top.append(el("strong",labels[w.status]||w.status),el("small",`权限：${w.access}`));
    box.append(top,el("div",w.cwd),el("small",`预计重置：${new Date(w.resets_at*1000).toLocaleString()} · 校验：${w.check_result||"unknown"}`));
    if(w.status==="waiting"){
      const btns=el("div",null,"btns");
      btns.append(button("立即检查",()=>action("wake_now",{id:w.id})),button("取消预约",()=>action("cancel_wakeup",{id:w.id})));
      box.append(btns);
    }
    $("queue").append(box);
  }
}

async function poll(){
  const gen=generation;
  try{
    const request={topic,cursor,force_quota:force};
    if(!topic&&windowId&&!manualPicked)request.agy_conversation_id=windowId;
    force=false;
    const data=await call("panel_poll",request);
    if(gen===generation){
      render(data);
      if(gen===generation)cursor=data.cursor;
    }
  }catch(e){
    if(gen===generation)$("feedback").textContent=e.message;
  }finally{
    setTimeout(poll,1200);
  }
}

$("topic").onchange=e=>{
  $("feedback").textContent="";
  switchTopic(e.target.value,true);
};

$("renameTopic").onclick=()=>{
  if(!topic||!snapshot)return;
  const cur=snapshot.topics.find(t=>String(t.id)===topic);
  $("renameInput").value=cur?.display_name||cur?.topic||"";
  $("renameRow").hidden=false;
  $("renameInput").focus();
  $("renameInput").select();
};
$("cancelRename").onclick=closeRename;
async function submitRename(){
  if(!topic||busy)return;
  const targetId=Number(topic);
  const name=$("renameInput").value.trim();
  busy=true;
  $("saveRename").disabled=true;
  try{
    const r=await call("panel_action",{action:"rename_conversation",payload:{conversation_id:targetId,display_name:name}});
    closeRename();
    $("feedback").textContent=r.display_name?`已重命名为「${r.display_name}」`:"已恢复默认 topic 名称";
  }catch(e){
    $("feedback").textContent=e.message;
  }finally{
    busy=false;
    $("saveRename").disabled=false;
  }
}
$("saveRename").onclick=submitRename;
$("renameInput").onkeydown=e=>{
  if(e.key==="Enter"){e.preventDefault();submitRename();}
  else if(e.key==="Escape"){e.preventDefault();closeRename();}
};

$("delTopic").onclick=async()=>{
  if(!topic||busy)return;
  if(delArmId!==topic){
    delArmId=topic;
    $("delTopic").textContent="确认删除";
    $("delTopic").setAttribute("aria-label","确认删除");
    $("delTopic").classList.add("danger");
    if(delTimer)clearTimeout(delTimer);
    delTimer=setTimeout(disarmDelete,4000);
    $("feedback").textContent="再次点击「确认删除」以移除此面板记录（不会删除 Codex/Antigravity 原生历史）";
    return;
  }
  const targetId=Number(topic);
  disarmDelete();
  busy=true;
  try{
    await call("panel_action",{action:"delete_conversation",payload:{conversation_id:targetId}});
    topic="";
    generation++;
    cursor=0;
    resetTopicView();
    $("feedback").textContent="已删除该对话条目";
  }catch(e){
    $("feedback").textContent=e.message;
  }finally{
    busy=false;
  }
};

for(const key of ["auto_detect_5h","warmup_enabled","ac_prevent_sleep","warmup_time"]){
  $(key).onchange=e=>action("settings",{[key]:e.target.type==="checkbox"?e.target.checked:e.target.value});
}

$("refresh").onclick=()=>{force=true;$("feedback").textContent="正在刷新官方额度…"};
$("reserve").onclick=()=>{$("recent").value&&action("reserve",{thread_id:$("recent").value})};
$("warm").onclick=()=>action("warmup_now");
$("chatTab").onclick=()=>tab(false,true);
$("wakeTab").onclick=()=>tab(true,true);

function applyToolTarget(obj){
  if(!obj)return;
  if(!userChoseTab&&obj.view==="wake")tab(true);
  if(obj.agy_conversation_id){
    windowId=String(obj.agy_conversation_id).trim().toLowerCase();
    manualPicked=false;
  }
  if(obj.conversation_id!=null&&Number(obj.conversation_id)>=0){
    manualPicked=false;
    switchTopic(String(obj.conversation_id),false);
  }else if(obj.agy_conversation_id){
    switchTopic("",false);
  }
}

app.ontoolinput=({arguments:args}={})=>{
  applyToolTarget(args);
};
app.ontoolresult=result=>{
  applyToolTarget(result?.structuredContent);
};
app.onhostcontextchanged=theme;

app.connect().then(()=>{
  theme(app.getHostContext());
  poll();
  setInterval(quota,1000);
}).catch(e=>{
  $("feedback").textContent=e.message;
});
