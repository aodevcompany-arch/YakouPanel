import { useState } from 'react';
import { Alert, Button, Card, Col, Form, Row, Select, Space, Statistic, Switch, Table, Tag, Typography } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { apiClient } from '../../apiClient';

type Translate = (en: string, fr: string, ar: string) => string;
export type ProPlan = {id:string;name:string;disk_quota_mb:number;memory_limit_mb:number;cpu_quota_percent:number;bandwidth_quota_mb:number;max_domains:number};
export type ProCatalog = {plans:ProPlan[];restricted?:boolean};
type Partner = {user_id:string;username?:string;email?:string;enabled:boolean};
type Account = {id:string;username?:string;email:string;reseller_id:string;suspended:boolean;package_id?:string|null};
type Action = {id:number;reseller_id:string;client_id:string;action:string;package_id?:string|null;status:string};
type Policy = {restricted:boolean;package_ids:string[]};
type NewAction = {client_id:string;action:string;package_id?:string};
const adminBase='/admin/yakou-resellers';
const accountName=(a?:{username?:string;email?:string},id?:string)=>[a?.username,a?.email].filter(Boolean).join(' · ')||id||'—';
export function useResellerCatalog(admin:boolean,userID?:string) {
 const base=admin?adminBase:'/me/yakou-reseller';
 return useQuery({queryKey:['yakou-pro-catalog',admin,userID],enabled:!!userID,queryFn:async()=> (await apiClient.get<ProCatalog>(`${base}/pro/plans`)).data,retry:false});
}
function PolicyEditor({id,plans,busy,l,userID,onSave}:{id:string;plans:ProPlan[];busy:boolean;l:Translate;userID?:string;onSave:(id:string,p:Policy)=>Promise<void>}) {
 const q=useQuery({queryKey:['yakou-pro-policy',userID,id],queryFn:async()=> (await apiClient.get<Policy>(`${adminBase}/${id}/policy`)).data,retry:false});
 if(q.isError)return <Alert type="error" message={l('Cannot load policy','Politique indisponible','تعذر تحميل السياسة')} action={<Button onClick={()=>void q.refetch()}>Retry</Button>}/>;
 if(!q.data)return <Typography.Text>{l('Loading…','Chargement…','جار التحميل…')}</Typography.Text>;
 return <Form<Policy> key={`${id}-${q.dataUpdatedAt}`} layout="vertical" initialValues={q.data} onFinish={async v=>{await onSave(id,v);await q.refetch();}}>
 <Form.Item name="restricted" label={l('Require approved package','Exiger une offre autorisée','فرض باقة معتمدة')} valuePropName="checked"><Switch/></Form.Item>
 <Form.Item name="package_ids" label={l('Allowed hosting packages','Offres autorisées','الباقات المسموح بها')}><Select mode="multiple" showSearch optionFilterProp="label" options={plans.map(p=>({value:p.id,label:p.name}))}/></Form.Item>
 <Alert type="info" showIcon message={l('Restricted + empty = no new hosting requests. Existing clients remain unchanged.','Restriction + liste vide = aucune nouvelle demande. Les clients existants restent inchangés.','تفعيل التقييد مع قائمة فارغة يمنع الطلبات الجديدة. لا تتغير الحسابات الموجودة.')}/>
 <Button style={{marginTop:12}} type="primary" htmlType="submit" loading={busy}>{l('Save policy','Enregistrer','حفظ السياسة')}</Button></Form>;
}
export function YakouResellerPro({admin,userID,partners,clients,catalog,busy,l,run}:{admin:boolean;userID?:string;partners:Partner[];clients:Account[];catalog:ProCatalog|undefined;busy:boolean;l:Translate;run:(fn:()=>Promise<unknown>,done?:()=>void)=>Promise<void>}) {
 const base=admin?adminBase:'/me/yakou-reseller';
 const [partner,setPartner]=useState<string>();const [form]=Form.useForm<NewAction>();
 const kind=Form.useWatch('action',form);const plans=catalog?.plans??[];
 const q=useQuery({queryKey:['yakou-pro-actions',admin,userID],enabled:!!userID,queryFn:async()=> (await apiClient.get<{actions:Action[]}>(`${base}/pro/actions`)).data,retry:false});
 const actions=q.data?.actions??[];
 const act=async(fn:()=>Promise<unknown>,done?:()=>void)=>{await run(fn,done);await q.refetch();};
 const actionName=(k:string)=> k==='suspend'?l('Suspend','Suspendre','تعليق'):k==='unsuspend'?l('Reactivate','Réactiver','إعادة التفعيل'):l('Change package','Changer d’offre','تغيير الباقة');
 const metric=(v:number,unit:string)=>v?`${v} ${unit}`:l('Unlimited','Illimité','غير محدود');
 return <Space orientation="vertical" size="middle" style={{width:'100%'}}>
 <Card title={l('Reseller PRO · Package policies','Reseller PRO · Politiques d’offres','Reseller PRO · سياسات الباقات')} extra={admin?<Link to="/yakou-admin/packages">{l('Manage packages','Gérer les offres','إدارة الباقات')}</Link>:null}>
 {!catalog&&<Alert type="warning" message={l("Package catalog unavailable or loading","Catalogue en cours de chargement ou indisponible","كتالوج الباقات قيد التحميل أو غير متاح")}/>}
 {admin?<Space orientation="vertical" style={{width:'100%'}}><Select style={{width:'100%'}} showSearch optionFilterProp="label" placeholder={l('Choose reseller','Choisir un revendeur','اختر موزعاً')} value={partner} onChange={setPartner} options={partners.map(p=>({value:p.user_id,label:accountName(p,p.user_id)}))}/>{partner&&catalog&&<PolicyEditor key={partner} id={partner} userID={userID} plans={plans} l={l} busy={busy} onSave={async(id,p)=>{await run(()=>apiClient.put(`${base}/${id}/policy`,p));}}/>}</Space>:<>
 <Alert showIcon type="info" message={catalog?.restricted?l('Choose an administrator-approved package when requesting hosting.','Choisissez une offre autorisée lors de la demande.','اختر باقة معتمدة من الإدارة عند إرسال الطلب.'):l('Legacy request mode. Ask your administrator to enable package policies.','Mode historique. Demandez à l’administration d’activer les offres.','الوضع السابق للطلبات؛ اطلب من الإدارة تفعيل سياسة الباقات.')}/>
 <Table<ProPlan> rowKey="id" dataSource={plans} pagination={{pageSize:5}} scroll={{x:650}} columns={[{title:l('Plan','Offre','الباقة'),dataIndex:'name'},{title:'SSD',render:(_,p)=>metric(p.disk_quota_mb,'MB')},{title:'RAM',render:(_,p)=>metric(p.memory_limit_mb,'MB')},{title:'CPU',render:(_,p)=>metric(p.cpu_quota_percent,'%')},{title:l('Bandwidth','Trafic','النطاق الترددي'),render:(_,p)=>metric(p.bandwidth_quota_mb,'MB')},{title:l('Domains','Domaines','النطاقات'),render:(_,p)=>metric(p.max_domains,'')}]}/></>}
 </Card>
 <Card title={l('Account lifecycle · administrator approval','Cycle de vie · validation administrateur','إدارة الحسابات · موافقة الإدارة')} extra={<Button onClick={()=>void q.refetch()} loading={q.isFetching}>{l('Refresh','Actualiser','تحديث')}</Button>}>
 <Row gutter={[12,12]}><Col xs={24} sm={8}><Statistic title={l('Pending (shown)','En attente (affichées)','المعلقة (المعروضة)')} value={actions.filter(a=>a.status==='pending').length}/></Col><Col xs={24} sm={8}><Statistic title={l('Completed (shown)','Terminées (affichées)','المكتملة (المعروضة)')} value={actions.filter(a=>a.status==='completed').length}/></Col><Col xs={24} sm={8}><Statistic title={l('Accounts (shown)','Comptes (affichés)','الحسابات (المعروضة)')} value={clients.length}/></Col></Row>
 <Alert style={{margin:'12px 0'}} type="info" showIcon message={l('Requests never change live services. An administrator performs the action in Users; completion checks the current account state.','Les demandes ne modifient pas les services. L’administrateur exécute l’action dans Users puis confirme ; l’état du compte est vérifié.','الطلب لا يعدل الخدمات مباشرة. تنفذ الإدارة العملية في Users ثم تؤكدها، ويتحقق النظام من حالة الحساب.')}/>
 {!admin&&<Form<NewAction> form={form} layout="vertical" onFinish={v=>void act(()=>apiClient.post(`${base}/pro/actions`,{client_id:v.client_id,action:v.action,package_id:v.action==='change_package'?v.package_id:null}),()=>form.resetFields())}>
 <Row gutter={[12,12]}><Col xs={24} md={8}><Form.Item name="client_id" label={l('My client','Mon client','عميلي')} rules={[{required:true}]}><Select showSearch optionFilterProp="label" options={clients.map(a=>({value:a.id,label:accountName(a,a.id)}))}/></Form.Item></Col><Col xs={24} md={8}><Form.Item name="action" label="Action" rules={[{required:true}]}><Select options={['suspend','unsuspend',...(plans.length?['change_package']:[])].map(k=>({value:k,label:actionName(k)}))}/></Form.Item></Col>{kind==='change_package'&&<Col xs={24} md={8}><Form.Item name="package_id" label={l('New package','Nouvelle offre','الباقة الجديدة')} rules={[{required:true}]}><Select options={plans.map(p=>({value:p.id,label:p.name}))}/></Form.Item></Col>}</Row><Button type="primary" htmlType="submit" loading={busy} disabled={!clients.length||q.isError}>{l('Submit action request','Envoyer la demande','إرسال الطلب')}</Button></Form>}
 {q.isError&&<Alert type="error" message={l('Cannot load action history','Historique indisponible','تعذر تحميل السجل')}/>}
 <Table<Action> rowKey="id" loading={q.isLoading} dataSource={actions} pagination={{pageSize:10}} scroll={{x:700}} columns={[{title:'ID',dataIndex:'id'},{title:l('Account','Compte','الحساب'),render:(_,a)=>admin?<Link to={`/yakou-admin/users/${a.client_id}`}>{accountName(clients.find(c=>c.id===a.client_id),a.client_id)}</Link>:accountName(clients.find(c=>c.id===a.client_id),a.client_id)},{title:'Action',render:(_,a)=>actionName(a.action)},{title:l('Package','Offre','الباقة'),render:(_,a)=>plans.find(p=>p.id===a.package_id)?.name??a.package_id??'—'},{title:'Status',render:(_,a)=><Tag color={a.status==='pending'?'gold':a.status==='completed'?'green':'default'}>{a.status}</Tag>},{title:l('Manage','Gérer','إدارة'),render:(_,a)=>a.status==='pending'?(admin?<Space wrap><Link to={`/yakou-admin/users/${a.client_id}`}>{l('Open account','Ouvrir le compte','فتح الحساب')}</Link><Button size="small" disabled={busy} onClick={()=>{if(window.confirm(l('Confirm the account state was changed by an administrator?','Confirmer la modification effective du compte ?','هل نفذت الإدارة التغيير فعلياً؟')))void act(()=>apiClient.post(`${base}/pro/actions/${a.id}/resolve`,{decision:'completed'}));}}>{l('Verify & complete','Vérifier & terminer','تحقق وإكمال')}</Button><Button danger size="small" disabled={busy} onClick={()=>{if(window.confirm(l('Reject?','Refuser ?','رفض؟')))void act(()=>apiClient.post(`${base}/pro/actions/${a.id}/resolve`,{decision:'rejected'}));}}>{l('Reject','Refuser','رفض')}</Button></Space>:<Button size="small" danger disabled={busy} onClick={()=>{if(window.confirm(l('Cancel?','Annuler ?','إلغاء؟')))void act(()=>apiClient.post(`${base}/pro/actions/${a.id}/cancel`));}}>{l('Cancel','Annuler','إلغاء')}</Button>):null}]}/>
 </Card></Space>;
}
