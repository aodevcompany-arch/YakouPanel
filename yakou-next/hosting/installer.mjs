/**
 * YakouPanel Next native installer, using the authenticated RC1 application API.
 * Transport is injected from the host panel; no stored passwords, root token,
 * third-party API, fabricated catalogue, or direct shell execution.
 */
export class InstallerError extends Error {
  constructor(message,code="validation"){super(message);this.code=code;}
}
const arr=x=>{if(!x||!Array.isArray(x.data))throw new InstallerError("Unexpected panel response","contract");return x.data;};
const httpError=e=>{
  const code=e?.response?.status;
  return new InstallerError(code===401?"Sign in again":code===403?"Your account is not authorized":code===409?"Installation conflicts with an existing site":code===422?"The server rejected the installation settings":code?"Panel request failed (HTTP "+code+")":"Panel request could not be verified. Refresh before retrying.",code||"transport");
};
export function normalizePath(raw=""){
  const text=String(raw).trim().replace(/^\/+|\/+$/g,"");
  if(text.length>200||text.includes("\\")||text.split("/").some(x=>x==="."||x===".."||!x||!/^[a-zA-Z0-9_-][a-zA-Z0-9_.-]*$/.test(x))&&text!=="")throw new InstallerError("Choose a simple relative directory without traversal.");
  return text;
}
export function validateFields(schema={},params={}){
  const result={};
  for(const k of Object.keys(params))if(!Object.hasOwn(schema,k))throw new InstallerError("Unknown installer field: "+k);
  for(const [k,s] of Object.entries(schema)){
    let v=params[k];
    if(v===undefined||v===null||v===""){if(s.required)throw new InstallerError("Required field: "+k);continue}
    if(s.type==="bool"){if(typeof v!=="boolean")throw new InstallerError("Expected true/false: "+k)}
    else{
      if(typeof v!=="string")throw new InstallerError("Expected text: "+k);
      if(s.type==="email"&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v))throw new InstallerError("Invalid email: "+k);
      if(s.type==="enum"&&!(s.values||[]).includes(v))throw new InstallerError("Invalid option: "+k);
      if(!["string","password","email","enum"].includes(s.type))throw new InstallerError("Unsupported server field: "+k);
      if(s.reserved?.some(x=>x.toLowerCase()===v.toLowerCase()))throw new InstallerError("Reserved value: "+k);
      if(s.pattern){let regex;try{regex=new RegExp(s.pattern)}catch{/* RE2 patterns can differ; server validates */}if(regex&&!regex.test(v))throw new InstallerError("Invalid value: "+k)}
    }
    result[k]=v;
  }
  return result;
}
const overlap=(a,b)=>a===b||!a||!b||a.startsWith(b+"/")||b.startsWith(a+"/");
export function planInstall(apps,domains,installed,request){
  const app=apps.find(x=>x.name===request.app_type);
  const domain=domains.find(x=>x.id===request.domain_id);
  if(!app||!domain)throw new InstallerError("Select a live application and a domain available to this account.");
  const dir=normalizePath(request.subdirectory);
  if(app.root_only&&(dir||request.use_www))throw new InstallerError("This application must be installed at the domain root without www.");
  if(domain.reverse_proxy===true||domain.web_enabled===false||domain.is_enabled===false)throw new InstallerError("This domain is not an active web hosting target.");
  const php=domain.php_version;
  if(php&&app.supported_php_versions?.length&&!app.supported_php_versions.includes(php))throw new InstallerError("Select a compatible PHP version first: "+app.supported_php_versions.join(", "));
  if(installed.some(r=>r.domain_id===domain.id&&overlap(normalizePath(r.subdirectory||""),dir)))throw new InstallerError("This path overlaps an existing application. No overwrite attempted.");
  return {app_type:app.name,domain_id:domain.id,subdirectory:dir,use_www:!!request.use_www,params:validateFields(app.install_param_schema||{},request.params||{})};
}
export function createInstaller(api){
  if(!api||typeof api.get!=="function"||typeof api.post!=="function")throw new InstallerError("Authenticated panel API client required");
  let submitting=false;
  async function get(path,options){try{return (await api.get(path,options)).data}catch(e){throw httpError(e)}}
  async function list(path){
    const output=[];let page=1;
    while(page<=100){
      const response=await get(path,{params:{page,page_size:100}});
      const rows=arr(response);output.push(...rows);
      const total=Number(response.total??rows.length);
      if(output.length>=total)return output;
      if(!rows.length)throw new InstallerError("Incomplete server pagination","contract");
      page++;
    }
    throw new InstallerError("Too many rows; filter in the hosting panel","contract");
  }
  async function load(){
    const [catalog,domains,installed]=await Promise.all([get("/applications/registry"),list("/domains"),list("/applications")]);
    return {apps:arr(catalog),domains,installed};
  }
  async function install(request){
    if(submitting)throw new InstallerError("Installation already being submitted");
    submitting=true;
    try{
      // Refresh server-derived registry and account domain scope just before POST.
      const {apps,domains,installed}=await load();
      const body=planInstall(apps,domains,installed,request);
      let r;
      try{r=await api.post("/applications",body)}catch(e){throw httpError(e)}
      if(r.status!==202||typeof r.data?.id!=="string")throw new InstallerError("Panel did not return an accepted installation job. Refresh before retrying.","contract");
      return r.data;
    } finally {submitting=false;}
  }
  async function status(id){
    if(typeof id!=="string"||!/^[a-zA-Z0-9_-]{1,100}$/.test(id))throw new InstallerError("Invalid application ID");
    return get("/applications/"+encodeURIComponent(id));
  }
  async function wait(id,{interval=3000,timeout=300000,signal}={}){
    const end=Date.now()+timeout;
    while(Date.now()<end&&!signal?.aborted){
      const result=await status(id);
      if(["ready","failed","deleted"].includes(result.status))return result;
      await new Promise(resolve=>setTimeout(resolve,interval));
    }
    return {id,status:"not_verified"};
  }
  return {load,install,status,wait};
}
