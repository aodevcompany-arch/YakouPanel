import {createInstaller} from "./installer.mjs";
// Mount into a real authenticated YakouPanel page. Native DOM, no HTML from API.
const n=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
const input=(name,type="text")=>{const e=n("input");e.name=name;e.type=type;return e;};
const label=(text,field)=>{const l=n("label",text);l.append(field);return l;};
export function mountInstaller(root,api){
  const service=createInstaller(api), abort=new AbortController();
  const shell=n("section",undefined,"yn-installer"),heading=n("header"),title=n("div"),h=n("h1","Application installer"),intro=n("p","Install and manage applications using your hosting account.");
  title.append(h,intro);const refresh=n("button","Refresh");heading.append(title,refresh);
  const message=n("div",undefined,"yn-notice");message.setAttribute("role","status");message.hidden=true;
  const search=input("search","search");search.placeholder="Search applications";const grid=n("div",undefined,"yn-catalog");
  const installed=n("div",undefined,"yn-installed"),ititle=n("h2","Installed applications");installed.append(ititle);
  const table=n("table"),thead=n("thead"),tr=n("tr");for(const t of ["Application","Domain","Directory","Status","Action"])tr.append(n("th",t));thead.append(tr);const tbody=n("tbody");table.append(thead,tbody);installed.append(table);
  const dialog=n("dialog"),form=n("form"),dialogTitle=n("h2"),fields=n("div",undefined,"yn-fields"),controls=n("div",undefined,"yn-actions"),cancel=n("button","Cancel"),submit=n("button","Install");cancel.type="button";submit.type="submit";controls.append(cancel,submit);form.append(dialogTitle,fields,controls);dialog.append(form);
  const credentials=n("dialog"),credTitle=n("h2","Installation credentials"),credBody=n("pre"),done=n("button","Close");credentials.append(credTitle,credBody,done);
  done.onclick=()=>{credBody.textContent="";credentials.close()};credentials.addEventListener("close",()=>{credBody.textContent=""});
  shell.append(heading,message,search,grid,installed,dialog,credentials);root.replaceChildren(shell);
  let state={apps:[],domains:[],installed:[]},busy=false,interval;
  const report=text=>{message.textContent=text||"";message.hidden=!text};
  function row(items){const r=n("tr");for(const v of items){const td=n("td");if(v instanceof Node)td.append(v);else td.textContent=v??"—";r.append(td)}return r}
  function render(){
    const q=search.value.toLowerCase().trim();grid.replaceChildren();
    for(const app of state.apps.filter(a=>[a.display_name,a.description,...(a.tags||[])].join(" ").toLowerCase().includes(q))){
      const card=n("article",undefined,"yn-app"),title=n("h3",app.display_name||app.name),desc=n("p",app.description||""),meta=n("small",app.supported_php_versions?.length?"PHP "+app.supported_php_versions.join(" / "):"");
      const b=n("button","Install");b.type="button";b.disabled=busy||!state.domains.length;b.onclick=()=>open(app);card.append(title,desc,meta,b);grid.append(card)
    }
    if(!grid.childElementCount)grid.append(n("p","No matching applications returned by the server."));
    tbody.replaceChildren();
    for(const item of state.installed){const b=n("button","Status");b.onclick=async()=>{try{const result=await service.status(item.id);report(result.status==="ready"?"Installation ready: "+(result.domain_name||""):result.status==="failed"?"Installation failed. Review the panel installation job.":"Installation status: "+result.status);await reload()}catch(e){report(e.message)}};tbody.append(row([item.app_type,item.domain_name||item.domain_id,item.subdirectory||"/",item.status,b]))}
    if(!state.installed.length){const td=n("td","No installations recorded.");td.colSpan=5;const r=n("tr");r.append(td);tbody.append(r)}
  }
  async function reload(){try{state=await service.load();if(!abort.signal.aborted)render()}catch(e){report(e.message)}}
  function open(app){
    if(busy)return; fields.replaceChildren();dialogTitle.textContent="Install "+(app.display_name||app.name);
    if(app.install_notice)fields.append(n("p",app.install_notice));
    const domain=n("select");domain.name="domain_id";domain.required=true;for(const d of state.domains){const option=n("option",d.name||d.id);option.value=d.id;domain.append(option)}
    const dir=input("subdirectory");dir.value=app.root_only?"":app.default_subdirectory||"";dir.disabled=!!app.root_only;
    const www=input("use_www","checkbox");www.disabled=!!app.root_only;
    fields.append(label("Domain",domain),label("Directory (empty means domain root)",dir),label("Use www",www));
    const definitions=Object.entries(app.install_param_schema||{}),widgets=[];
    for(const [key,spec] of definitions){let el;
      if(spec.type==="enum"){el=n("select");for(const v of spec.values||[]){const o=n("option",v);o.value=v;el.append(o)}}
      else{el=input(key,spec.type==="password"?"password":spec.type==="email"?"email":spec.type==="bool"?"checkbox":"text");if(spec.type==="password")el.autocomplete="new-password"}
      el.required=!!spec.required&&spec.type!=="bool";if(spec.default!==undefined&&spec.type!=="bool"&&spec.type!=="password")el.value=String(spec.default);
      if(spec.type==="bool")el.checked=spec.default===true;widgets.push([key,spec,el]);fields.append(label(spec.label||key.replaceAll("_"," "),el))
    }
    form.onsubmit=async e=>{
      e.preventDefault();if(busy)return;busy=true;submit.disabled=true;cancel.disabled=true;
      const params={};for(const [key,spec,el] of widgets)if(spec.type==="bool")params[key]=el.checked;else if(el.value!=="")params[key]=el.value;
      try{
        const job=await service.install({app_type:app.name,domain_id:domain.value,subdirectory:dir.value,use_www:www.checked,params});
        for(const [,spec,el] of widgets)if(spec.type==="password")el.value="";
        dialog.close();report("Installation accepted. Waiting for the server job.");
        if(job.admin_password){credBody.textContent="Username: "+(job.admin_username||"")+"\nPassword: "+job.admin_password+"\nSave these credentials privately. They are not stored by this interface.";credentials.showModal()}
        await reload();
        const result=await service.wait(job.id,{signal:abort.signal});
        if(!abort.signal.aborted){report(result.status==="ready"?"Installation completed according to the panel. Open the website and verify it.":result.status==="failed"?"Installation failed. Review the job in the panel.":"Installation result not yet verified. Refresh to check again.");await reload()}
      }catch(e){report(e.message);if(dialog.open){alert(e.message)}}
      finally{busy=false;submit.disabled=false;cancel.disabled=false;render()}
    };
    dialog.showModal();
  }
  cancel.onclick=()=>{if(!busy){form.reset();fields.replaceChildren();dialog.close()}};
  dialog.addEventListener("cancel",e=>{if(busy)e.preventDefault();else fields.replaceChildren()});
  refresh.onclick=reload;search.oninput=render;reload();interval=setInterval(()=>{if(!busy)reload()},15000);
  return ()=>{abort.abort();clearInterval(interval);credBody.textContent="";root.replaceChildren()};
}
