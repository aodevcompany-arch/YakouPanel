const $=id=>document.getElementById(id), fmt=t=>t?new Date(t).toLocaleString():"Never";
let me=null,devices=[],view="fleet",timer=null,loading=false;
const csrf=()=>decodeURIComponent(document.cookie.split("; ").find(x=>x.startsWith("yakou_csrf="))?.split("=")[1]||"");
async function api(path,method="GET",data){
 const headers={"Accept":"application/json"};if(method!=="GET")headers["X-CSRF-Token"]=csrf();
 if(data!==undefined)headers["Content-Type"]="application/json";
 const r=await fetch(path,{method,headers,credentials:"same-origin",body:data===undefined?undefined:JSON.stringify(data)});
 if(!r.ok){const x=await r.json().catch(()=>({}));throw Error(x.error||"Request failed ("+r.status+")")}
 return r.json();
}
function notice(message){$("notice").hidden=!message;$("notice").textContent=message||""}
function row(parent,values){const tr=document.createElement("tr");for(const value of values){const td=document.createElement("td");if(value instanceof Node)td.append(value);else td.textContent=value??"—";tr.append(td)}parent.append(tr);return tr}
function btn(text,on){const b=document.createElement("button");b.type="button";b.textContent=text;b.onclick=on;return b}
function show(v){view=v;for(const id of ["fleet","history","geofences","alerts"])$(id).hidden=id!==v;
 document.querySelectorAll("nav button").forEach(b=>b.classList.toggle("selected",b.dataset.view===v));
 $("heading").textContent={fleet:"Fleet overview",history:"Position history",geofences:"Geofences",alerts:"Alerts"}[v];notice("");refresh()}
function tokenDialog(id,token){$("token-info").textContent="Device "+id+". Keep the token private; it is shown only once. Send JSON position batches with Authorization: Bearer <token>."; $("token-value").textContent=token?location.origin+"/api/ingest/"+id+"\n\n"+token:"TCP Codec 8 device enrolled. Configure the approved source network and private listener."; $("token-dialog").showModal()}
async function fleet(){devices=await api("/api/devices");const active=devices.filter(d=>d.active===1);
 $("enrolled").textContent=active.length;$("online").textContent=active.filter(d=>d.received&&Date.now()/1000-d.received<300).length;$("quota").textContent=active.length+"/"+me.quota;
 const el=$("device-rows");el.replaceChildren();$("empty-devices").hidden=devices.length!==0;
 for(const d of devices){const actions=document.createElement("div");actions.append(btn("History",()=>{$("history-device").value=d.id;show("history")}));
 if(d.active&&me.role==="owner"){if(d.protocol==="http")actions.append(btn("Rotate token",async()=>{if(!confirm("Invalidate the previous device token?"))return;try{const r=await api("/api/devices/"+d.id+"/token","POST");tokenDialog(d.id,r.token)}catch(e){notice(e.message)}}));actions.append(btn("Revoke",async()=>{if(!confirm("Disable incoming data from this device? Existing history is retained."))return;try{await api("/api/devices/"+d.id+"/revoke","POST");notice("Device access revoked.");refresh()}catch(e){notice(e.message)}}))}
 row(el,[d.name+(d.active?"":" (revoked)"),d.protocol,fmt(d.ts),d.speed==null?"—":d.speed+" km/h",actions]);}
 const picker=$("history-device"),old=picker.value;picker.replaceChildren();for(const d of devices){const o=document.createElement("option");o.value=d.id;o.textContent=d.name;picker.append(o)}if(devices.some(d=>d.id===old))picker.value=old;
}
function draw(rows){const c=$("route"),ctx=c.getContext("2d"),w=c.width,h=c.height;ctx.clearRect(0,0,w,h);ctx.fillStyle="#f5f8fa";ctx.fillRect(0,0,w,h);const ps=rows.filter(r=>r.valid).reverse();ctx.strokeStyle="#d7e3e9";for(let i=0;i<10;i++){ctx.beginPath();ctx.moveTo(i*w/10,0);ctx.lineTo(i*w/10,h);ctx.stroke()}for(let i=0;i<6;i++){ctx.beginPath();ctx.moveTo(0,i*h/6);ctx.lineTo(w,i*h/6);ctx.stroke()}if(!ps.length){ctx.font="18px system-ui";ctx.fillStyle="#658092";ctx.fillText("No valid positions recorded",24,38);return}
 const lat=ps.map(x=>x.lat),lon=ps.map(x=>x.lon),a=Math.min(...lon),b=Math.max(...lon),u=Math.min(...lat),v=Math.max(...lat);
 const scale=Math.max((b-a)/(w-56),(v-u)/(h-56),1e-6);const coords=ps.map(p=>[28+(p.lon-a)/scale,h-28-(p.lat-u)/scale]);ctx.strokeStyle="#197979";ctx.lineWidth=3;ctx.beginPath();coords.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));ctx.stroke();const [x,y]=coords.at(-1);ctx.fillStyle="#d16d36";ctx.beginPath();ctx.arc(x,y,6,0,2*Math.PI);ctx.fill();}
async function history(){if(!devices.length)await fleet();const id=$("history-device").value;const rows=id?await api("/api/devices/"+id+"/history"):[];$("history-rows").replaceChildren();for(const p of rows)row($("history-rows"),[fmt(p.ts),p.lat.toFixed(6),p.lon.toFixed(6),p.speed,p.valid?"Valid":"No fix"]);draw(rows);
 const p=rows.find(x=>x.valid);$("location").replaceChildren();if(p){$("location").append("Latest valid point: "+p.lat+", "+p.lon+" · ");const a=document.createElement("a");a.textContent="Open map";a.href="https://www.openstreetmap.org/?mlat="+encodeURIComponent(p.lat)+"&mlon="+encodeURIComponent(p.lon)+"#map=15/"+p.lat+"/"+p.lon;a.target="_blank";a.rel="noopener noreferrer";$("location").append(a)}else $("location").textContent="No location recorded.";
 $("download").disabled=!id;}
async function fences(){const values=await api("/api/geofences");$("fence-list").replaceChildren();for(const f of values){const x=document.createElement("div");x.className="fence";x.textContent=f.name+" — "+f.radius_m+" m · "+f.lat+", "+f.lon;$("fence-list").append(x)}}
async function alerts(){const items=await api("/api/alerts");$("alert-rows").replaceChildren();for(const a of items)row($("alert-rows"),[fmt(a.ts),a.device,a.kind,a.detail]);$("empty-alerts").hidden=!!items.length}
async function refresh(){if(!me||loading)return;loading=true;try{await ({fleet,history,geofences:fences,alerts}[view])()}catch(e){notice(e.message)}finally{loading=false}}
async function enter(){me=await api("/api/me");$("tenant").textContent=me.tenant;$("account").textContent=me.email;$("app").hidden=false;$("login").hidden=true;$("add-device").hidden=me.role!=="owner";$("fence-form").hidden=me.role!=="owner";show("fleet");clearInterval(timer);timer=setInterval(refresh,10000)}
$("login-form").onsubmit=async e=>{e.preventDefault();$("login-error").textContent="";const f=new FormData(e.target);try{await api("/api/login","POST",{email:f.get("email"),password:f.get("password")});e.target.reset();await enter()}catch(e){$("login-error").textContent=e.message}};
$("logout").onclick=async()=>{try{await api("/api/logout","POST");location.reload()}catch(e){notice(e.message)}};
document.querySelectorAll("nav button").forEach(b=>b.onclick=()=>show(b.dataset.view));$("refresh").onclick=refresh;$("add-device").onclick=()=>$("device-dialog").showModal();$("cancel-device").onclick=()=>$("device-dialog").close();$("close-token").onclick=()=>{$("token-value").textContent="";$("token-dialog").close()};$("protocol").onchange=()=>{$("tcp-options").hidden=$("protocol").value!=="teltonika8"};
$("device-form").onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target),p={name:f.get("name"),protocol:f.get("protocol"),speed_limit:Number(f.get("speed_limit"))};if(p.protocol==="teltonika8"){p.imei=f.get("imei");p.source_cidr=f.get("source_cidr")}try{const d=await api("/api/devices","POST",p);$("device-dialog").close();e.target.reset();$("tcp-options").hidden=true;tokenDialog(d.id,d.token);refresh()}catch(e){alert(e.message)}};
$("fence-form").onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);try{await api("/api/geofences","POST",{name:f.get("name"),lat:Number(f.get("lat")),lon:Number(f.get("lon")),radius_m:Number(f.get("radius_m"))});e.target.reset();refresh()}catch(e){notice(e.message)}};
$("history-device").onchange=refresh;$("download").onclick=()=>{const id=$("history-device").value;if(id)location.href="/api/devices/"+id+"/history.csv"};
enter().catch(()=>{}); 
