import { Alert, Card, Tag, Typography } from "antd";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import type { ServerCapabilities } from "../../../hooks/useServerCapabilities";
import type { ServerStatusEnvelope } from "../../../hooks/useServerStatus";

type Props = { status?: ServerStatusEnvelope; caps?: ServerCapabilities; failed: boolean };
export function EnterpriseReadiness({ status, caps, failed }: Props) {
  const { t } = useTranslation();
  const stale = failed || !!status?.meta?.services?.stale || !!status?.errors?.services;
  const state = (unit: string, enabled?: boolean) => {
    if (enabled === false) return <Tag>{t("yakou.enterpriseDisabled", "Disabled")}</Tag>;
    const found = !stale && status?.services?.services.find(s => s.unit === unit);
    if (!found) return <Tag>{t("yakou.unknown", "Unknown")}</Tag>;
    return <Tag color={found.active === "active" ? "green" : "orange"}>{found.active}</Tag>;
  };
  const modules = [
    { name: "yakouShield 360", note: t("yakou.enterpriseShield", "Firewall, WAF, malware and audit controls"), link: "/yakou-admin/security", available: caps?.security_enabled !== false, badge: state("crowdsec.service", caps?.security_enabled) },
    { name: "yakouCage", note: t("yakou.enterpriseCage", "Account limits and PHP process isolation; test cross-account access"), link: "/yakou-admin/packages", available: true, badge: <Tag>{t("yakou.enterpriseReview", "Verify")}</Tag> },
    { name: "yakouMail", note: t("yakou.enterpriseMail", "Mailboxes, delivery checks and sending limits"), link: "/yakou-admin/mail/deliverability", available: caps?.mail_enabled !== false, badge: state("yakoupanel-stalwart.service", caps?.mail_enabled) },
    { name: "yakouBackup", note: t("yakou.enterpriseBackup", "Schedules, off-site destinations and restore drills"), link: "/yakou-admin/backups", available: true, badge: <Tag>{t("yakou.enterpriseReview", "Verify")}</Tag> },
    { name: "yakouDNS / SSL", note: t("yakou.enterpriseDNS", "Public DNS, NAT and certificate issuance"), link: "/yakou-admin/ssl", available: true, badge: state("pdns.service", caps?.dns_enabled) },
    { name: "yakouUpdate", note: t("yakou.enterpriseUpdates", "Reviewed custom releases; keep OS security updates enabled"), link: "/yakou-admin/updates", available: true, badge: <Tag>{t("yakou.enterpriseManaged", "Managed")}</Tag> },
  ];
  return <Card size="small" title="yakouPanel · Enterprise operations" style={{ marginBottom: 16 }}>
    <Alert type="info" showIcon style={{marginBottom:12}} message={t("yakou.enterpriseNotice", "Service status is not a security certification.")} description={t("yakou.enterpriseNoticeDesc", "Complete tenant isolation, external mail, certificate renewal and full restore tests before selling hosting.")} />
    <div className="yk-enterprise-grid">{modules.map(m => <Card size="small" key={m.name}><div className="yk-enterprise-module"><div>{m.badge}</div><h3>{m.name}</h3><Typography.Paragraph type="secondary">{m.note}</Typography.Paragraph>{m.available && <Link to={m.link}>{t("yakou.enterpriseOpen", "Open controls")} →</Link>}</div></Card>)}</div>
  </Card>;
}
