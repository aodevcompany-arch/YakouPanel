import test from "node:test";
import assert from "node:assert/strict";
import {createInstaller,normalizePath,planInstall,validateFields} from "./installer.mjs";
const apps=[{name:"wordpress",display_name:"WordPress",supported_php_versions:["8.3","8.4"],install_param_schema:{admin_email:{type:"email",required:true},site_title:{type:"string",required:true}}},{name:"rootapp",root_only:true}];
const domains=[{id:"domain-a",name:"example.test",php_version:"8.3"}];
const body={app_type:"wordpress",domain_id:"domain-a",subdirectory:"blog",use_www:false,params:{admin_email:"a@example.test",site_title:"Shop"}};
test("reject unsafe subdirectory and incompatible PHP",()=>{
 for(const p of ["../escape","a/../b","a\\b","a//b","%2e%2e","a?b"])assert.throws(()=>normalizePath(p));
 assert.equal(normalizePath("/shop/blog/"),"shop/blog");
 assert.throws(()=>planInstall(apps,[{...domains[0],php_version:"7.4"}],[],body),/compatible PHP/);
});
test("reject cross-account guessed domain and overlapping application",()=>{
 assert.throws(()=>planInstall(apps,domains,[],{...body,domain_id:"another"}),/domain available/);
 assert.throws(()=>planInstall(apps,domains,[{domain_id:"domain-a",subdirectory:"blog"}],{...body,subdirectory:"blog/news"}),/overlaps/);
 assert.throws(()=>planInstall(apps,domains,[],{...body,app_type:"rootapp",params:{}}),/domain root/);
});
test("descriptor validation",()=>{
 assert.throws(()=>validateFields(apps[0].install_param_schema,{admin_email:"invalid",site_title:"x"}));
 assert.throws(()=>validateFields(apps[0].install_param_schema,{...body.params,extra:"bad"}));
 assert.deepEqual(validateFields(apps[0].install_param_schema,body.params),body.params);
});
function mock(){
 const calls=[];let count=0;const api={async get(path,opts){calls.push(["GET",path]);if(path==="/applications/registry")return {data:{data:apps}};if(path==="/domains")return {data:{data:domains,total:1}};if(path==="/applications")return {data:{data:[],total:0}};if(path==="/applications/job1")return {data:{id:"job1",status:++count>1?"ready":"installing"}};throw Error("Unhandled");},async post(path,data){calls.push(["POST",path,data]);return {status:202,data:{id:"job1",status:"pending"}}}};
 return {api,calls};
}
test("actual native API contract and polling; no fake success before readiness",async()=>{
 const {api,calls}=mock(),service=createInstaller(api);const job=await service.install(body);assert.equal(job.status,"pending");assert.deepEqual(calls.at(-1),["POST","/applications",body]);
 const result=await service.wait(job.id,{interval:1,timeout:1000});assert.equal(result.status,"ready");
});
test("server error does not become fake success or retry automatically",async()=>{
 const {api}=mock();let posts=0;api.post=async()=>{posts++;throw {response:{status:403}}};const service=createInstaller(api);
 await assert.rejects(()=>service.install(body),/not authorized/);assert.equal(posts,1);
});
test("pagination fetches owned/visible rows across every page",async()=>{
 const {api}=mock();let pages=0;const old=api.get;api.get=async(path,o)=>path==="/domains"?{data:{data:[{id:"d"+(++pages)}],total:2}}:old(path,o);
 const x=await createInstaller(api).load();assert.equal(x.domains.length,2);
});
