import { useState } from "react";
import { Alert, Button, Card, Col, Input, InputNumber, Popconfirm, Row, Space, Table, Tag, Typography } from "antd";
import { GlobalOutlined, MailOutlined, ShieldCheckOutlined, TeamOutlined } from "@icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { useAuth, useOptionalAuth } from "../../auth/AuthContext";
import { apiClient } from "../../apiClient";

type Account = { user_id: string; username?: string; email: string; status: string; device_limit: number };
type Links = { gps?: string; webmail?: string; fleet?: string; self_service_limit?: number; password_setup?: boolean };
type Result = { account?: Account; accounts?: Account[]; links: Links };
export function useSuiteLinks(admin = false) {
  const user = useOptionalAuth()?.user;
  return useQuery({ queryKey: ["yakou-suite-public-links", user?.id, admin], queryFn: async () => (await apiClient.get<Links>(admin ? "/admin/yakou-suite/links" : "/me/yakou-suite/links")).data, enabled: !!user?.id, retry: false, staleTime: 30000 });
}
export function YakouTenantSuite({ admin = false }: { admin?: boolean }) {
  const { i18n } = useTranslation();
  const l = (en: string, fr: string, ar: string) => i18n.language.startsWith("ar") ? ar : i18n.language.startsWith("fr") ? fr : en;
  const { user } = useAuth();
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(5);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState(false);
  const [success, setSuccess] = useState(false);
  const base = admin ? "/admin/yakou-suite" : "/me/yakou-suite";
  const data = useQuery({ queryKey: ["yakou-suite", user?.id, admin], queryFn: async () => (await apiClient.get<Result>(base + "/gps")).data, enabled: !!user?.id, refetchInterval: 15000, retry: false });
  const eligible = useQuery({ queryKey: ["yakou-suite-eligible", user?.id, q], queryFn: async () => (await apiClient.get<{ accounts: Account[] }>(base + "/eligible", { params: { q } })).data.accounts, enabled: admin && !!user?.id, retry: false });
  const links = data.data?.links;
  const rows = data.data?.accounts ?? [];
  const own = data.data?.account;
  async function submit(id?: string, action: "approve" | "revoke" | "reactivate" = "approve") {
    setBusy(id ?? "request"); setError(false); setSuccess(false);
    try {
      await apiClient.post(admin ? `${base}/gps/${id}/${action}` : `${base}/gps`, admin ? (action === "approve" ? { device_limit: limit } : {}) : { password });
      setPassword(""); setSuccess(true); await data.refetch(); if (admin) await eligible.refetch();
    } catch { setError(true); } finally { setBusy(""); }
  }
  const status = (s: string) => {
    const labels: Record<string, string> = {
      pending: l("Pending approval", "En attente", "بانتظار الموافقة"), queued: l("Queued", "En file", "في قائمة التنفيذ"), processing: l("Provisioning", "Création", "قيد الإنشاء"), revoking: l("Suspension pending", "Suspension en cours", "قيد الإيقاف"), active: l("Active", "Actif", "نشط"), failed: l("Review required", "À vérifier", "يحتاج مراجعة"), revoked: l("Revoked", "Suspendu", "موقوف"), reactivating: l("Reactivating", "Réactivation en cours", "قيد إعادة التفعيل"), restore_failed: l("Reactivation needs review", "Réactivation à vérifier", "إعادة التفعيل تحتاج مراجعة"),
    };
    return <Tag color={s === "active" ? "success" : s === "failed" || s === "revoked" || s === "restore_failed" ? "error" : "processing"}>{labels[s] ?? s}</Tag>;
  };
  const approvedButton = (r: Account) => <Button type="primary" size="small" disabled={!links?.gps || !!busy || limit < 1 || limit > 500} loading={busy === r.user_id} onClick={() => void submit(r.user_id)}>{l("Provision GPS", "Créer GPS", "إنشاء GPS")}</Button>;
  const open = (url?: string) => { if (url) window.open(url, "_blank", "noopener,noreferrer"); };
  async function openGPS() {
    if (admin) { open(links?.gps); return; }
    if (own?.status !== "active" || links?.gps !== "https://gps.boxed.website/") return;
    setBusy("gps-sso"); setError(false); setSuccess(false);
    try {
      const result = (await apiClient.post<{code: string; destination: string}>(base + "/sso", {})).data;
      if (!/^[A-Za-z0-9_-]{43}$/.test(result.code) || result.destination !== links.gps + "yakou/sso/start") throw new Error("Invalid SSO response");
      // A fragment is not sent in HTTP requests. The dedicated GPS page erases
      // the short-lived one-time code from history before posting it locally.
      const launch = document.createElement("a");
      launch.href = result.destination + "#" + result.code;
      launch.referrerPolicy = "origin";
      launch.rel = "noopener";
      document.body.appendChild(launch); launch.click(); launch.remove();
    } catch { setError(true); } finally { setBusy(""); }
  }

  return <Space direction="vertical" size={18} style={{width:"100%"}}>
    <section className="yk-suite-hero"><div><span className="yk-suite-kicker">YAKOUPANEL / TENANT SUITE</span><h1>{admin ? l("Connected services", "Services connectés", "الخدمات المتكاملة") : l("Your services", "Vos services", "خدمات حسابك")}</h1><p>{l("Hosting · Mail · Fleet management", "Hébergement · Mail · Gestion de flotte", "الاستضافة · البريد · إدارة الأسطول")}</p></div><ShieldCheckOutlined /></section>
    {data.isError && <Alert type="error" showIcon message={l("Could not load account services", "Services indisponibles", "تعذر تحميل الخدمات")} />}
    {error && <Alert type="error" showIcon message={l("Request rejected. Check the hosting account contact email, status and service configuration.", "Requête refusée. Vérifiez l’email du compte, son état et les services.", "تعذر تنفيذ الطلب. تحقق من البريد الإلكتروني لحساب الاستضافة وحالته وإعداد الخدمات.")} />}
    {success && <Alert type="success" showIcon message={l("Request recorded. The local worker processes approved accounts.", "Demande enregistrée. Le service local traite les comptes approuvés.", "سُجل الطلب. العامل المحلي يعالج الحسابات الموافق عليها.")} />}
    {!links?.gps && !data.isLoading && !data.isError && <Alert type="warning" showIcon message={l("GPS is not published on this server.", "GPS non publié sur ce serveur.", "لم تُنشر خدمة GPS على هذا الخادم.")} />}
    <Row gutter={[16,16]}><Col xs={24} lg={12}><Card className="yk-suite-card" loading={data.isLoading}><div className="yk-suite-cardtop"><span className="yk-suite-icon"><GlobalOutlined/></span>{admin ? <Tag color="blue">GPS</Tag> : own?.status ? status(own.status) : <Tag>{l("Not activated", "Non activé", "غير مفعل")}</Tag>}</div><Typography.Title level={3}>YakouGPS</Typography.Title><Typography.Paragraph type="secondary">{l("Independent GPS login, device quota and private fleet data.", "Compte GPS indépendant, quota appareils et flotte privée.", "حساب GPS مستقل وحد للأجهزة وبيانات أسطول خاصة.")}</Typography.Paragraph>
    {!admin && own?.status && <div className="yk-suite-details"><div><small>{l("Login", "Identifiant", "اسم الدخول")}</small><strong>{own.email}</strong></div><div><small>{l("Devices", "Appareils", "الأجهزة")}</small><strong>{own.device_limit}</strong></div></div>}
    <Space wrap><Button onClick={() => {void data.refetch(); if (admin) void eligible.refetch();}} loading={data.isFetching}>{l("Refresh", "Actualiser", "تحديث")}</Button>{(admin || own?.status === "active") && <Button type="primary" disabled={!links?.gps} loading={busy === "gps-sso"} onClick={() => void openGPS()}>{admin ? l("Open YakouGPS", "Ouvrir YakouGPS", "فتح YakouGPS") : l("Open GPS (automatic login)", "Ouvrir GPS (connexion automatique)", "فتح GPS (دخول تلقائي)")}</Button>}{!admin && (!own?.status || own.status === "pending") && <Space direction="vertical">{links?.password_setup && <><Typography.Text>{l("Choose a GPS-only password (12–64 printable ASCII characters, no spaces)", "Choisissez un mot de passe GPS (12–64 caractères ASCII, sans espaces)", "اختر كلمة مرور خاصة بـGPS (12–64 حرفاً لاتينياً أو رمزاً دون مسافات)")}</Typography.Text><Input.Password autoComplete="new-password" maxLength={64} value={password} onChange={e=>setPassword(e.target.value)} /></>}<Button type="primary" disabled={!links?.gps || !!busy || (!!links?.password_setup && !/^[!-~]{12,64}$/.test(password)) || (!!own?.status && !links?.password_setup)} loading={busy === "request"} onClick={() => void submit()}>{(links?.self_service_limit ?? 0)>0 ? l("Create my GPS account", "Créer mon compte GPS", "إنشاء حساب GPS") : l("Request activation", "Demander activation", "طلب التفعيل")}</Button>{(links?.self_service_limit ?? 0)>0 && <Typography.Text type="secondary">{links?.self_service_limit} {l("devices included", "appareils inclus", "أجهزة مسموحة")}</Typography.Text>}</Space>}</Space>
    {!admin && own?.status === "revoked" && <Alert style={{marginTop:12}} type="warning" showIcon message={l("GPS access is suspended. Contact your hosting administrator for reactivation.", "Accès GPS suspendu. Contactez votre administrateur pour la réactivation.", "خدمة GPS موقوفة. تواصل مع المسؤول لإعادة تفعيل الحساب.")} />}{!admin && own?.status === "active" && <Typography.Paragraph type="secondary" style={{marginTop:12,marginBottom:0}}>{l("Open GPS for automatic login. Your GPS password remains available for direct login.", "Ouvrez GPS pour une connexion automatique. Votre mot de passe GPS reste disponible en connexion directe.", "افتح GPS للدخول تلقائياً. تبقى كلمة مرور GPS متاحة للدخول المباشر.")}</Typography.Paragraph>}</Card></Col>
    <Col xs={24} lg={12}><Card className="yk-suite-card" loading={data.isLoading}><div className="yk-suite-cardtop"><span className="yk-suite-icon yk-suite-mail"><MailOutlined/></span><Tag color={links?.webmail ? "success" : "default"}>Roundcube</Tag></div><Typography.Title level={3}>YakouMail</Typography.Title><Typography.Paragraph type="secondary">{l("Use your existing mailbox address and mailbox password. No duplicate mail storage.", "Adresse et mot de passe de votre boîte existante. Aucun stockage dupliqué.", "استعمل عنوان صندوق البريد الحالي وكلمة مروره. لا توجد نسخة ثانية من الرسائل.")}</Typography.Paragraph><Space wrap><Button type="primary" disabled={!links?.webmail} onClick={() => open(links?.webmail)}>{l("Open Roundcube", "Ouvrir Roundcube", "فتح Roundcube")}</Button><Button href={admin ? "/yakou-admin/mail" : "/yakou-panel/mail-domains"}>{l("Webmail SSO (choose mailbox)", "Webmail SSO (choisir une boîte)", "دخول تلقائي للبريد (اختر الصندوق)")}</Button></Space></Card></Col></Row>
    {admin && <Card title={<Space><TeamOutlined/>{l("Provision hosting accounts", "Provisionner les comptes", "إنشاء حسابات GPS للزبائن")}</Space>}><Alert style={{marginBottom:16}} type="info" showIcon message={l("Create ordinary GPS users only. Passwords are generated on the server; retrieve them via the documented root-only procedure.", "Création d'utilisateurs GPS ordinaires. Mot de passe généré sur le serveur, récupération root documentée.", "إنشاء مستخدمين عاديين فقط. تُولد كلمة المرور على الخادم وتُستلم عبر إجراء Root موثق.")}/><Space wrap style={{marginBottom:16}}><Input.Search placeholder={l("Search email or username", "Email ou identifiant", "البحث بالبريد أو الاسم")} onSearch={setQ} allowClear/><Typography.Text>{l("Device limit", "Limite appareils", "حد الأجهزة")}</Typography.Text><InputNumber min={1} max={500} precision={0} value={limit} onChange={v=>setLimit(v ?? 5)}/></Space>
    <Table<Account> rowKey="user_id" size="small" scroll={{x:600}} dataSource={eligible.data ?? []} loading={eligible.isLoading} pagination={{pageSize:8}} columns={[{title:l("Hosting account", "Compte hébergement", "حساب الاستضافة"),dataIndex:"email",render:(_,r)=><Space direction="vertical" size={0}><Typography.Text strong>{r.username || r.user_id}</Typography.Text>{r.email || <Tag color="warning">{l("Contact email required", "Email requis", "البريد مطلوب")}</Tag>}</Space>},{title:l("Action", "Action", "الإجراء"),render:(_,r)=>r.email ? approvedButton(r) : <Button disabled>{l("Add email first", "Ajouter email", "أضف البريد")}</Button>}]}/>
    <Typography.Title level={4}>{l("Requests and accounts", "Demandes et comptes", "الطلبات والحسابات")}</Typography.Title><Table<Account> rowKey="user_id" size="small" scroll={{x:650}} dataSource={rows} pagination={{pageSize:10}} columns={[{title:"Email",dataIndex:"email",render:(_,r)=><Space direction="vertical" size={0}><Typography.Text strong>{r.username || r.user_id}</Typography.Text>{r.email || <Tag color="warning">{l("Contact email required", "Email requis", "البريد مطلوب")}</Tag>}</Space>},{title:l("Status", "État", "الحالة"),dataIndex:"status",render:status},{title:l("Devices", "Appareils", "الأجهزة"),dataIndex:"device_limit"},{title:l("Action", "Action", "الإجراء"),render:(_,r)=>r.status==="pending"?approvedButton(r):<Space wrap><Typography.Text copyable>{r.user_id}</Typography.Text>{r.status==="active"&&<Popconfirm title={l("Disable GPS access?", "Suspendre l’accès GPS ?", "إيقاف حساب GPS؟")} onConfirm={()=>submit(r.user_id,"revoke")}><Button danger size="small" disabled={!!busy} loading={busy===r.user_id}>{l("Suspend GPS", "Suspendre GPS", "إيقاف GPS")}</Button></Popconfirm>}{r.status==="revoked"&&<Popconfirm title={l("Reactivate the existing GPS account with the same devices and password?", "Réactiver le compte GPS existant avec les mêmes appareils et mot de passe ?", "إعادة تفعيل حساب GPS الحالي بنفس الأجهزة وكلمة المرور؟")} onConfirm={()=>submit(r.user_id,"reactivate")}><Button type="primary" size="small" disabled={!links?.gps || !!busy} loading={busy===r.user_id}>{l("Reactivate GPS", "Réactiver GPS", "إعادة تفعيل GPS")}</Button></Popconfirm>}</Space>}]}/></Card>}
  </Space>;
}
