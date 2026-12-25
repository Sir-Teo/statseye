// What the pages have in common. Each has D, C and T, its document, the competition and its teams.
// Elements. Text only ever goes in as text: names come from outside.
function el(tag,more,...kids){
 const svg=["svg","g","path","line","rect","circle","text"].includes(tag);
 const e=svg?document.createElementNS("http://www.w3.org/2000/svg",tag):document.createElement(tag);
 for(const [k,v] of Object.entries(more||{})){
  if(v==null||v===false)continue;
  if(k==="on")for(const [n,f] of Object.entries(v))e.addEventListener(n,f);
  else if(k==="style")e.style.cssText=v;else e.setAttribute(k,v===true?"":v)}
 e.append(...kids.flat(9).filter(k=>k!=null&&k!==false));return e}
const name=id=>T[id]?T[id].name:id==null?"nobody":id;
const WORDS={champion:"wins the title"};
const asks=w=>WORDS[w]||(w.startsWith("reaches ")?(w.slice(8)===C.field?"makes the playoffs":
 "reaches the "+w.slice(8).replace(/_/g," ")):w.replace(/_/g," "));
const short=w=>w==="champion"?"title":w==="reaches "+C.field?"playoffs":w.replace("reaches ","").replace(/_/g," ");
const match=g=>`${name(g.away)} at ${name(g.home)}`;
const named=text=>text.replace(/[\w-]+/g,w=>Object.hasOwn(D.games,w)?match(D.games[w]):w);
const turn=n=>n<=4?"Q"+n:n===5?"OT":`OT${n-4}`;
const left=c=>c==null?"":c<60?c.toFixed(c%1?1:0)+" s":`${Math.floor(c/60)}:${String(Math.floor(c%60)).padStart(2,"0")}`;
const pct=p=>p==null?"none":p===0?"0%":p===1?"100%":p<.001?"<0.1%":p>.999?">99.9%":(100*p).toFixed(1)+"%";
const pts=d=>d==null?"":Math.abs(d)<5e-5?"0.00":(d>0?"+":"−")+(100*Math.abs(d)).toFixed(2);
const num=(v,n=1)=>v==null?"none":v.toFixed(n).replace("-","−");
const clock=new Intl.DateTimeFormat("en-US",{timeZone:D.zone||"UTC",hour:"numeric",minute:"2-digit"}),
 exact=new Intl.DateTimeFormat("en-US",{timeZone:D.zone||"UTC",hour:"numeric",minute:"2-digit",
 second:"2-digit"}),day=new Intl.DateTimeFormat("en-US",{timeZone:D.zone||"UTC",month:"short",day:"numeric"});
const at=t=>clock.format(t),sharp=t=>exact.format(t);
const cap=w=>w[0].toUpperCase()+w.slice(1);
const plural=(n,one,many)=>`${n} ${n===1?one:many||one+"s"}`;
// Points a side has that no game gave it, as a small line under its total. Nothing where there are none.
const takenAway=n=>n?el("small",{class:"small"},plural(Math.abs(n),"point")+(n<0?" taken away":" given")):null;
function last(list,t){let a=0,b=list.length;while(a<b){const m=a+b>>1;list[m].t<=t?a=m+1:b=m}return a-1}

// What a piece of news said, from its actions.
const TOLD={attempt:"misses",turnover:"loses the ball",foul:"foul",period_start:"period begins",period_end:"period ends",
 end:"game ends",stoppage:"stoppage",substitution:"substitution",play:"play"};
function says(g,r){const i=r.items.find(i=>i.points>0)||r.items.find(i=>i.kind==="attempt"||i.kind==="turnover")||r.items[r.items.length-1];
 if(i.said==="withdrawn")return "an action is taken back";
 const who=i.who&&i.who[0]||i.side&&name(g[i.side]);
 const plain=i.points>0||i.kind==="attempt"||i.kind==="turnover";
 const what=i.points===1?"makes a free throw":i.points>0?`scores ${i.points}`:plain?TOLD[i.kind]:i.type&&i.type!=="Not Available"?i.type.toLowerCase():TOLD[i.kind]||i.kind;
 return (i.said==="corrected"?"corrected: ":"")+(who?who+(plain?" ":", "):"")+what}

// Where a number comes from.
function rows(list){return el("dl",{},list.filter(Boolean).map(([k,v])=>[el("dt",{},k),el("dd",{},v)]))}
const code=t=>el("code",{},t==null?"none":String(t));
let trail=[];
function show(make,back){if(!back)trail.push(make);const body=make();
 why.replaceChildren(...body.flat(9).filter(Boolean),el("div",{class:"row",style:"margin-top:16px"},
  trail.length>1&&el("button",{on:{click(){trail.pop();show(trail[trail.length-1],true)}}},"Back"),
  el("button",{on:{click(){why.close()}}},"Close")));
 if(!why.open)why.showModal();why.scrollTop=0}
why.addEventListener("close",()=>{trail=[]});
function button(text,make,more){return el("button",{class:"num",...more,on:{click(e){e.stopPropagation();show(make)}}},text)}

// Charts.
function tell(e,list,head){tip.replaceChildren(el("span",{},head),...list.map(([c,v,n])=>el("div",{},
 c&&el("i",{style:`background:${c}`}),el("b",{},v),el("span",{},n))));
 tip.style.display="block";const b=tip.getBoundingClientRect();
 tip.style.left=Math.max(8,Math.min(innerWidth-b.width-8,e.clientX+14))+"px";
 tip.style.top=Math.max(8,Math.min(innerHeight-b.height-8,e.clientY+14))+"px"}
const hush=()=>{tip.style.display="none"};
function ticks(a,b,n=4){const raw=(b-a)/n,mag=10**Math.floor(Math.log10(raw||1)),
 step=[1,2,5,10].map(k=>k*mag).find(s=>s>=raw)||mag,out=[];
 for(let v=Math.ceil(a/step)*step;v<=b+step*1e-9;v+=step)out.push(+v.toFixed(10));return out}
// Lines over the night. Each series is {name,color,points:[{t,v,mark}]}, where v null is a gap.
function lines(series,{height=260,low,high,onpick,unit=pct,upto=S.t,from=T0,till=T1,head=sharp,ends=true,axis=null}={}){
 const W=narrow()?460:1120,H=height,L=52,R=ends?150:12,top=12,bottom=24,w=W-L-R,h=H-top-bottom;
 const all=series.flatMap(s=>s.points.filter(p=>p.v!=null).map(p=>p.v));
 if(!all.length)return el("p",{},"There is nothing to draw yet.");
 let a=low??Math.min(...all),b=high??Math.max(...all);if(low==null){const pad=Math.max((b-a)*.12,.002*(unit===pct?1:500));a-=pad;b+=pad;if(unit===pct){a=Math.max(0,a);b=Math.min(1,b)}}
 const x=t=>L+w*(t-from)/(till-from||1),y=v=>top+h*(1-(v-a)/(b-a||1));
 const svg=el("svg",{viewBox:`0 0 ${W} ${H}`,role:"img","aria-label":series.map(s=>s.name).join(", ")});
 for(const v of ticks(a,b))svg.append(el("line",{class:"line",x1:L,x2:W-R,y1:y(v),y2:y(v)}),
  el("text",{x:L-8,y:y(v)+4,"text-anchor":"end"},unit===pct?+(100*v).toFixed(2)+"%":num(v,0)));
 svg.append(el("line",{class:"base",x1:L,x2:W-R,y1:H-bottom,y2:H-bottom}));
 const hours=axis||till-from>36e5*30?null:till-from>9e6?36e5:18e5;
 if(hours)for(let t=Math.ceil(from/hours)*hours;t<=till;t+=hours)svg.append(el("text",{x:x(t),y:H-6,"text-anchor":"middle"},at(t)));
 else for(let k=0,n=narrow()?2:4;k<=n;k++){const t=from+(till-from)*k/n;svg.append(el("text",{x:x(t),y:H-6,"text-anchor":k?k===n?"end":"middle":"start"},(axis||(t=>day.format(t)))(t)))}
 const tags=[];
 for(const s of series){let d="",on=false,prev=null;
  for(const p of s.points){if(p.v==null){on=false;prev=null;continue}
   d+=on?(s.smooth?`L${x(p.t).toFixed(1)} ${y(p.v).toFixed(1)}`:`H${x(p.t).toFixed(1)}V${y(p.v).toFixed(1)}`):`M${x(p.t).toFixed(1)} ${y(p.v).toFixed(1)}`;on=true;prev=p}
  if(prev&&!s.smooth&&upto<=till&&upto>prev.t)d+=`H${x(Math.min(upto,till)).toFixed(1)}`;
  svg.append(el("path",{class:"trace",d,stroke:s.color}));
  for(const p of s.points)if(p.mark&&p.v!=null)svg.append(el("circle",{cx:x(p.t),cy:y(p.v),r:4,fill:"var(--surface)",stroke:s.color,"stroke-width":2}));
  const e=s.points.filter(p=>p.v!=null).pop();
  if(e){const ex=x(s.smooth?e.t:Math.max(e.t,Math.min(upto,till)));svg.append(el("circle",{class:"dot",cx:ex,cy:y(e.v),r:5,fill:s.color}));
   tags.push({y:y(e.v),s,e,ex})}}
 if(ends){tags.sort((p,q)=>p.y-q.y);let floor=-99;for(const g of tags){g.at=Math.max(g.y,floor+16);floor=g.at}
  const over=Math.max(0,floor-(H-bottom));for(const g of tags){const ty=g.at-over;
   if(Math.abs(ty-g.y)>3||g.ex<W-R-2)svg.append(el("path",{d:`M${g.ex+7} ${g.y}L${W-R+6} ${ty}`,fill:"none",class:"base"}));
   svg.append(el("text",{class:"name",x:W-R+10,y:ty+4},`${unit(g.e.v)} ${g.s.name}`))}}
 const cross=el("line",{class:"cross",y1:top,y2:H-bottom,visibility:"hidden"});svg.append(cross);
 const hit=el("rect",{class:"hit",x:L,y:top,width:w,height:h});svg.append(hit);
 const times=[...new Set(series.flatMap(s=>s.points.map(p=>p.t)))].sort((p,q)=>p-q);
 const near=e=>{const b=svg.getBoundingClientRect(),t=from+(till-from)*((e.clientX-b.left)/b.width*W-L)/w;
  return times.reduce((p,q)=>Math.abs(q-t)<Math.abs(p-t)?q:p)};
 hit.addEventListener("pointermove",e=>{const t=near(e);cross.setAttribute("x1",x(t));cross.setAttribute("x2",x(t));
  cross.setAttribute("visibility","visible");
  tell(e,series.map(s=>{const p=s.points[last(s.points,t)];return p&&[s.color,p.v==null?"no projection":unit(p.v),s.name]}).filter(Boolean),head(t))});
 hit.addEventListener("pointerleave",()=>{cross.setAttribute("visibility","hidden");hush()});
 if(onpick){hit.style.cursor="pointer";hit.addEventListener("click",e=>onpick(near(e)))}
 return el("div",{class:"wide"},svg)}
// A window as narrow as a phone's, where a chart is drawn smaller, so that its words can be read and none of it is cut off.
function narrow(){return globalThis.innerWidth<=700}
// Bars to either side of nothing. items: [label,value,error,make]
function sides(items,head){const W=narrow()?460:1120,L=narrow()?170:250,R=narrow()?52:90,rowH=26,H=items.length*rowH+8,mid=L+(W-L-R)/2,
 most=Math.max(1e-6,...items.map(i=>Math.abs(i[1])+(i[2]||0)));
 const svg=el("svg",{viewBox:`0 0 ${W} ${H}`,role:"img","aria-label":head});
 items.forEach(([label,v,err,make],k)=>{const y=4+k*rowH,len=(W-L-R)/2*Math.abs(v)/most*.86,x=v<0?mid-len:mid;
  const r=Math.min(4,len),d=v<0?`M${mid} ${y+5}H${x+r}Q${x} ${y+5} ${x} ${y+5+r}V${y+17-r}Q${x} ${y+17} ${x+r} ${y+17}H${mid}Z`:
   `M${mid} ${y+5}H${mid+len-r}Q${mid+len} ${y+5} ${mid+len} ${y+5+r}V${y+17-r}Q${mid+len} ${y+17} ${mid+len-r} ${y+17}H${mid}Z`;
  const g=el("g",{},el("text",{class:"name",x:L-12,y:y+15,"text-anchor":"end"},label),
   len>.5&&el("path",{d,fill:v<0?"var(--less)":"var(--more)"}),
   el("text",{x:v<0?x-8:mid+len+8,y:y+15,"text-anchor":v<0?"end":"start",class:"name"},pts(v)),
   el("rect",{class:"hit",x:L,y,width:W-L-R,height:rowH}));
  if(make){g.style.cursor="pointer";g.addEventListener("click",()=>show(make))}
  g.addEventListener("pointermove",e=>tell(e,[[v<0?"var(--less)":"var(--more)",pts(v)+" points",err!=null?`give or take ${(200*err).toFixed(2)}`:""]],label));
  g.addEventListener("pointerleave",hush);svg.append(g)});
 svg.append(el("line",{class:"base",x1:mid,x2:mid,y1:0,y2:H}));return el("div",{class:"wide"},svg)}
const table=(head,body,more)=>el("div",{class:"scroll"},el("table",more||{},el("thead",{},el("tr",{},head.map(h=>
 h&&h.nodeType?h:el("th",{},h)))),el("tbody",{},body)));
const cells=(list,more)=>el("tr",more||{},list.map(c=>c&&c.tagName==="TD"?c:el("td",{},c)));
const asTable=(title,head,body)=>el("details",{},el("summary",{},title),table(head,body));
const section=(title,text,...kids)=>[el("h2",{},title),text&&el("p",{},text),...kids];
const card=(...kids)=>el("div",{class:"card"},...kids);
