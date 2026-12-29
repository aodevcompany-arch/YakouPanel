import { Alert, Button, Card, Input, Select, Space, Tag, Typography } from "antd";
import { useState } from "react";
import { useListQuery, useOneQuery } from "../../../hooks/useQueries";
import { DomainRateLimitSection } from "../domains/DomainRateLimitSection";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import { SafetyOutlined, BugOutlined, LockOutlined, ShieldCheckOutlined, ThunderboltOutlined, SearchOutlined } from "@icons";
import { useCrowdsecStatus, useCrowdsecMetrics } from "../../../hooks/useSecurityCrowdsec";
import { useMalwareStatus } from "../../../hooks/useSecurityMalware";
import { useUfwStatus } from "../../../hooks/useSecurityUfw";
import { useSnuffleupagusStatus } from "../../../hooks/useSecuritySnuffleupagus";
import { useAppArmorStatus } from "../../../hooks/useSecurityAppArmor";
import { useAideStatus } from "../../../hooks/useSecurityAide";

type TrafficDomain = { id: string; name: string; rate_limit_rps?: number; connection_limit?: number };
function TrafficControls() {
  const { t } = useTranslation();
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string | undefined>();
  const domains = useListQuery<TrafficDomain>({resource:"domains", params:{page:1,pageSize:25,q:search}});
  const domain = useOneQuery<TrafficDomain>({resource:"domains",id:selected});
  return <Space direction="vertical" style={{width:"100%"}}>
    <Input.Search value={draft} onChange={e=>setDraft(e.target.value)} onSearch={v=>{setSelected(undefined);setSearch(v.trim());}} placeholder={t("yakou.findDomain","Find a domain (first 25 matches)")} allowClear />
    <Select value={selected} onChange={setSelected} allowClear style={{width:"100%"}} placeholder={t("yakou.selectDomain","Select a domain")} options={domains.items.map(d=>({value:d.id,label:d.name}))} loading={domains.isLoading} />
    {domains.isError && <Alert type="warning" message={t("yakou.unavailable","Unavailable")} />}
    {selected && domain.isError && <Alert type="warning" message={t("yakou.unavailable","Unavailable")} />}
    {selected && domain.isLoading && <Typography.Text type="secondary">{t("yakou.loading","Loading…")}</Typography.Text>}
    {selected && domain.data?.id === selected && !domain.isError && <DomainRateLimitSection key={selected} domainId={selected} rateLimitRPS={domain.data.rate_limit_rps ?? 0} connectionLimit={domain.data.connection_limit ?? 0} />}
  </Space>;
}

export function YakouShieldOverview() {
  const { t } = useTranslation();
  const cs = useCrowdsecStatus(); const metrics = useCrowdsecMetrics();
  const malware = useMalwareStatus(); const ufw = useUfwStatus();
  const php = useSnuffleupagusStatus(); const aa = useAppArmorStatus(); const aide = useAideStatus();
  const state = (known: boolean | undefined, failed: boolean, loading: boolean) => {
    if (failed) return <Tag color="default">{t("yakou.unavailable", "Unavailable")}</Tag>;
    if (loading) return <Tag>{t("yakou.loading", "Loading…")}</Tag>;
    if (known === undefined) return <Tag>{t("yakou.unknown", "Unknown")}</Tag>;
    return <Tag color={known ? "green" : "orange"}>{known ? t("yakou.active", "Active") : t("yakou.review", "Review")}</Tag>;
  };
  const cards = [
    { title: "CrowdSec", icon: <SafetyOutlined />, desc: t("yakou.crowdsecDesc", "Engine & local API; verify WAF and bouncers in the module."), tab: "crowdsec", badge: state(cs.data ? cs.data.running && cs.data.lapi_reachable : undefined, cs.isError, cs.isLoading) },
    { title: "Malware / YARA-X", icon: <BugOutlined />, desc: t("yakou.malwareDesc", "Real-time monitor, scans, signatures and quarantine."), tab: "malware", badge: state(malware.data?.monitor_active, malware.isError, malware.isLoading) },
    { title: "UFW Firewall", icon: <LockOutlined />, desc: t("yakou.firewallDesc", "Inbound / outbound rules and ports."), tab: "ufw", badge: state(ufw.data?.active, ufw.isError, ufw.isLoading) },
    { title: "PHP Defense", icon: <ShieldCheckOutlined />, desc: t("yakou.phpDefenseDesc", "Snuffleupagus enforcement and incidents."), tab: "snuffleupagus", badge: state(php.data ? php.data.enabled && php.data.mode === "enforce" : undefined, php.isError, php.isLoading) },
    { title: "AppArmor", icon: <ShieldCheckOutlined />, desc: t("yakou.apparmorDesc", "Kernel confinement; inspect individual profile modes."), tab: "apparmor", badge: state(aa.data?.enabled, aa.isError, aa.isLoading) },
    { title: "AIDE", icon: <SearchOutlined />, desc: t("yakou.aideDesc", "File integrity baseline and changes."), tab: "aide", badge: state(aide.data?.enabled, aide.isError, aide.isLoading) },
  ];
  const metric = (v: number | undefined) => metrics.isError || v == null ? "—" : v.toLocaleString();
  return <Space direction="vertical" size="middle" style={{ width: "100%" }}>
    <div className="yk-shield-banner"><div><span className="yk-eyebrow">YAKOUPANEL / SECURITY</span><h2>yakouShield 360</h2><p>{t("yakou.shieldIntro", "Native defense modules • live status • no additional scanner subscription")}</p></div><SafetyOutlined /></div>
    <div className="yk-shield-metrics">
      <Card size="small"><Typography.Text type="secondary">{t("yakou.activeDecisions", "Active IP decisions")}</Typography.Text><strong>{metric(metrics.data?.decisions_active)}</strong></Card>
      <Card size="small"><Typography.Text type="secondary">{t("yakou.alerts", "CrowdSec alerts (reported total)")}</Typography.Text><strong>{metric(metrics.data?.alerts_total)}</strong></Card>
      <Card size="small"><Typography.Text type="secondary">{t("yakou.quarantine", "Automatic quarantine")}</Typography.Text><div>{state(malware.data?.quarantine_enabled, malware.isError, malware.isLoading)}</div></Card>
    </div>
    <div className="yk-shield-grid">{cards.map(c => <Card size="small" key={c.tab} className="yk-shield-module"><div className="yk-shield-cardtop"><span className="yk-shield-icon">{c.icon}</span>{c.badge}</div><h3>{c.title}</h3><Typography.Paragraph type="secondary">{c.desc}</Typography.Paragraph><Link to={`/yakou-admin/security?tab=${c.tab}`}>{t("yakou.manage", "Manage protection")} →</Link></Card>)}</div>
    <Card size="small" title={<Space><ThunderboltOutlined />{t("yakou.ddos", "DoS / DDoS protection")}</Space>}>
      <Typography.Paragraph>{t("yakou.ddosLocal", "Configure per-domain request and connection limits in Domains → Edit → Security. Limits must be tuned for each site; 0 disables a limit.")}</Typography.Paragraph>
      <TrafficControls />
      <Space wrap style={{marginTop:12}}><Link to="/yakou-admin/domains"><Button type="primary">{t("yakou.domainLimits", "Manage domain limits")}</Button></Link><Link to="/yakou-admin/security?tab=crowdsec"><Button>{t("yakou.waf", "WAF & IP decisions")}</Button></Link></Space>
      <Alert style={{ marginTop: 14 }} type="info" showIcon message={t("yakou.edgeTitle", "External network protection — setup required")} description={t("yakou.edgeBody", "AWS Shield Standard is included on AWS. Cloudflare Free can filter proxied website traffic; protect the origin against bypass and verify real client IP handling. Local rate limits cannot stop bandwidth saturation. This panel does not verify or configure external protection.")} />
    </Card>
  </Space>;
}
