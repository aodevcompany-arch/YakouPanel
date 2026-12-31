import { useState } from 'react';
import { Alert, Button, Card, Col, Input, Row, Space, Tag, Typography, theme } from 'antd';
import { useTranslation } from 'react-i18next';
import { MailOutlined, GlobalOutlined, ContainerOutlined, ShieldCheckOutlined, SquareTerminalOutlined } from '@icons';

type Service = 'roundcube' | 'traccar';
const cli = 'sudo python3 /opt/yakou-release/yakou-apps.py';
const validHost = (v: string) => v.length <= 253 && /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(v);
const validIP = (v: string) => /^\d{1,3}(\.\d{1,3}){3}$/.test(v) && v.split('.').every(n => Number(n) <= 255);
const validEmail = (v: string) => /^[a-z0-9._+%-]+@[a-z0-9.-]+\.[a-z]{2,}$/i.test(v);

export function YakouAppCenter() {
  const { token } = theme.useToken();
  const { i18n } = useTranslation();
  const l = (en: string, fr: string, ar: string) => i18n.language.startsWith('ar') ? ar : i18n.language.startsWith('fr') ? fr : en;
  const [service, setService] = useState<Service>('roundcube');
  const [mail, setMail] = useState('');
  const [host, setHost] = useState('');
  const [ip, setIP] = useState('');
  const [email, setEmail] = useState('');
  const [copied, setCopied] = useState('');
  const [copyError, setCopyError] = useState(false);
  const install = service === 'traccar' ? `${cli} install traccar` : validHost(mail) ? `${cli} install roundcube --mail-host ${mail}` : '';
  const publish = validHost(host) && validIP(ip) && validEmail(email) ? `${cli} publish ${service} --host ${host} --public-ip ${ip} --email '${email}'` : '';
  async function copy(value: string, id: string) { try { await navigator.clipboard.writeText(value); setCopied(id); setCopyError(false); } catch { setCopyError(true); } }
  const command = (title: string, value: string, id: string) => <div key={id} style={{background:token.colorBgLayout,border:`1px solid ${token.colorBorderSecondary}`,borderRadius:12,padding:14,minWidth:0}}><Space style={{width:'100%',justifyContent:'space-between'}}><Typography.Text strong>{title}</Typography.Text><Button size="small" disabled={!value} onClick={()=>void copy(value,id)}>{copied===id?l('Copied','Copié','تم النسخ'):l('Copy','Copier','نسخ')}</Button></Space><pre dir="ltr" style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere',fontSize:12,margin:'12px 0 0',color:token.colorTextSecondary}}>{value || l('Complete the fields below.','Complétez les champs.','أكمل الحقول المطلوبة.')}</pre></div>;
  return <Space orientation="vertical" size={20} style={{width:'100%'}}>
    <div style={{borderRadius:20,padding:'clamp(20px,4vw,42px)',background:'linear-gradient(125deg,#0b172b,#173b50 68%,#085f60)',color:'#fff',position:'relative',overflow:'hidden'}}>
      <div aria-hidden style={{position:'absolute',insetInlineEnd:-80,top:-125,width:330,height:330,border:'1px solid #ffffff20',borderRadius:'50%',boxShadow:'0 0 0 32px #ffffff09,0 0 0 65px #ffffff05',pointerEvents:'none'}}/>
      <Space wrap><Tag color="cyan">YAKOU PLATFORM</Tag><Tag color="geekblue">V1.4 BETA</Tag></Space>
      <h1 style={{fontSize:'clamp(26px,4vw,40px)',letterSpacing:'-0.8px',margin:'16px 0 6px',color:'#fff'}}>App Center</h1>
      <p style={{maxWidth:670,color:'#c5e4eb',fontSize:15,margin:'0 0 22px'}}>{l('Extend your hosting platform with optional, isolated services. Deploy from SSH, then publish over HTTPS.','Étendez votre plateforme avec des services isolés et optionnels. Déployez en SSH, puis publiez en HTTPS.','وسّع منصة الاستضافة بخدمات مستقلة واختيارية. ثبّت عبر SSH ثم انشر عبر HTTPS.')}</p>
      <Space wrap size={18}><span><ContainerOutlined/> Docker</span><span><ShieldCheckOutlined/> TLS</span><span><SquareTerminalOutlined/> {l('Operator only','Administrateur système','مدير النظام فقط')}</span></Space>
    </div>
    <Button type="primary" href="/yakou-admin/tenant-suite">{l("Manage tenant services", "Gérer les services clients", "إدارة خدمات الزبائن")}</Button>
    <Row gutter={[16,16]}>{(['roundcube','traccar'] as Service[]).map(s => { const isMail=s==='roundcube'; return <Col xs={24} lg={12} key={s}><Card style={{height:'100%',border:service===s?`2px solid ${token.colorPrimary}`:`2px solid ${token.colorBorderSecondary}`,borderRadius:16}}>
      <div style={{display:'flex',alignItems:'center',gap:14,marginBottom:18}}><div style={{display:'grid',placeItems:'center',width:54,height:54,borderRadius:15,color:isMail?'#075985':'#047857',background:isMail?'#e0f2fe':'#d1fae5',fontSize:28}}>{isMail?<MailOutlined/>:<GlobalOutlined/>}</div><div><Typography.Title level={4} style={{margin:0}}>{isMail?'Roundcube':'YakouGPS'}</Typography.Title><Typography.Text type="secondary">{isMail?'YakouMail PRO':'YakouGPS PRO'}</Typography.Text></div><Tag style={{marginInlineStart:'auto'}}>{l('Optional','Optionnel','اختياري')}</Tag></div>
      <Typography.Paragraph>{isMail?l('IMAP / SMTP webmail alongside Bulwark. Keep your existing Stalwart mailboxes.','Webmail IMAP / SMTP en complément de Bulwark. Conservez les boîtes Stalwart.','واجهة بريد IMAP / SMTP إلى جانب Bulwark مع نفس صناديق Stalwart.'):l('Vehicle tracking, maps and reports with an isolated MariaDB database.','Suivi GPS, cartes et rapports avec une base MariaDB isolée.','تتبع المركبات والخرائط والتقارير بقاعدة MariaDB مستقلة.')}</Typography.Paragraph>
      <Space wrap style={{marginBottom:18}}>{(isMail?['IMAPS 993','SMTP 587','Elastic UI']:['Live GPS','WebSocket','MariaDB']).map(x=><Tag key={x}>{x}</Tag>)}</Space><br/>
      <Button block type={service===s?'primary':'default'} onClick={()=>{setService(s);setHost('');setCopied('');}}>{service===s?l('Selected','Sélectionné','محدد'):l('Configure','Configurer','إعداد')}</Button>
    </Card></Col>; })}</Row>
    <Alert type="info" showIcon title={l('Operator workspace — no live status detected','Espace opérateur — état réel non détecté','فضاء المشغل — لا توجد قراءة مباشرة للحالة')} description={l('Commands run in SSH, not in this browser. Nothing is installed by selecting a card. Only deploy on isolated staging before accepting untrusted hosting users.','Les commandes s’exécutent en SSH, pas dans le navigateur. Sélectionner une carte n’installe rien. Déployez sur un VPS de test isolé.','تُنفذ الأوامر في SSH، ولا يؤدي اختيار البطاقة إلى تثبيت أي شيء. استخدم سيرفر اختبار معزول قبل استقبال مستخدمين غير موثوقين.')}/>
    <Row gutter={[16,16]}><Col xs={24} lg={13}><Card title={`01 / ${l('Deployment','Déploiement','التثبيت')}`} style={{borderRadius:16}}><Space orientation="vertical" size={16} style={{width:'100%'}}>
      {service==='roundcube'&&<label><Typography.Text strong>IMAP / SMTP hostname</Typography.Text><Input style={{marginTop:6}} placeholder="mail.panel.example.com" value={mail} onChange={e=>setMail(e.target.value.trim())}/></label>}
      {command(l('Install privately','Installer en privé','تثبيت خاص'),install,'install')}
      {command(l('Check actual containers','Vérifier les conteneurs','فحص الحاويات'),`${cli} status ${service}`,'status')}
      <Typography.Text type="secondary">{l('Use an SSH tunnel for initial testing. For GPS create the first admin and disable public registration before publishing.','Utilisez un tunnel SSH pour le test initial. Pour GPS créez le premier admin et désactivez les inscriptions publiques.','استخدم نفق SSH للاختبار الأول. بالنسبة لـGPS أنشئ المدير الأول وعطّل التسجيل العام قبل النشر.')}</Typography.Text>
      <Typography.Text code>127.0.0.1:{service==='roundcube'?19082:19083}</Typography.Text>
    </Space></Card></Col><Col xs={24} lg={11}><Card title={`02 / ${l('Public HTTPS','HTTPS public','النشر الآمن')}`} style={{borderRadius:16}}><Space orientation="vertical" size={12} style={{width:'100%'}}>
      <label>{l('Dedicated hostname','Sous-domaine dédié','نطاق فرعي مستقل')}<Input placeholder={service==='roundcube'?'webmail.example.com':'gps.example.com'} value={host} onChange={e=>setHost(e.target.value.trim())}/></label>
      <label>Public IPv4<Input placeholder="203.0.113.10" value={ip} onChange={e=>setIP(e.target.value.trim())}/></label>
      <label>ACME contact<Input type="email" placeholder="admin@example.com" value={email} onChange={e=>setEmail(e.target.value.trim())}/></label>
      {command('HTTPS / Let’s Encrypt',publish,'publish')}
      <Button block disabled={!validHost(host)} onClick={()=>window.open(`https://${host}`,'_blank','noopener,noreferrer')}>{l('Open HTTPS (after publishing)','Ouvrir HTTPS (après publication)','فتح HTTPS بعد النشر')}</Button>
    </Space></Card></Col></Row>
    <Card title={`03 / ${l('Operations','Exploitation','إدارة الخدمة')}`} style={{borderRadius:16}}><Row gutter={[12,12]}>{(['start','stop','restart','logs','unpublish'] as const).map(a=><Col key={a} xs={24} md={12} xl={8}>{command(a.toUpperCase(),`${cli} ${a} ${service}`,a)}</Col>)}</Row><Typography.Paragraph type="secondary" style={{marginTop:14,marginBottom:0}}>{l('Stop and unpublish retain volumes. Use Connected services for GPS tenant provisioning. Updates, automatic backup/restore and GPS billing are not implemented in this addon.','Stop et unpublish conservent les volumes. Utilisez Services connectés pour les comptes GPS. Mise à jour, sauvegarde/restauration automatique et facturation GPS non intégrées.','الإيقاف وإلغاء النشر يحتفظان بالبيانات. استخدم الخدمات المتكاملة لإنشاء حسابات GPS. التحديث والنسخ والاستعادة الآلية والفوترة غير مدمجة بعد.')}</Typography.Paragraph></Card>
    {copyError&&<Alert type="warning" showIcon title={l('Clipboard unavailable — select and copy the command manually.','Presse-papiers indisponible : sélectionnez la commande manuellement.','تعذر النسخ؛ حدد الأمر وانسخه يدوياً.')}/>}
  </Space>;
}
