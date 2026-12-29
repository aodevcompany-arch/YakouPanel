import { Alert, Button, Card, Empty, Space, Table, Tag, Typography } from "antd";
import { ShieldCheckOutlined, LockOutlined, KeyOutlined, FileTextOutlined, GlobalOutlined, ReloadOutlined } from "@icons";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useState } from "react";
import { useListQuery } from "../../hooks/useQueries";
import { useServerCapabilities } from "../../hooks/useServerCapabilities";
import type { Domain } from "../../components/domains/types";
import { getSSLTag } from "../../utils/sslState";

export function YakouClientShield() {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const q = useListQuery<Domain>({ resource: "domains", params: {page, pageSize} });
  const caps = useServerCapabilities();
  const tools = [
    { title: t("yakou.shieldSSL"), body: t("yakou.shieldSSLDesc"), icon: <LockOutlined />, path: "/yakou-panel/ssl" },
    { title: t("yakou.shieldAccount"), body: t("yakou.shieldAccountDesc"), icon: <ShieldCheckOutlined />, path: "/yakou-panel/profile" },
    { title: t("yakou.clientTerminal"), body: t("yakou.clientTerminalDesc"), icon: <KeyOutlined />, path: "/yakou-panel/terminal" },
    { title: t("yakou.shieldLogs"), body: t("yakou.shieldLogsDesc"), icon: <FileTextOutlined />, path: "/yakou-panel/logs" },
    { title: t("yakou.shieldDomains"), body: t("yakou.shieldDomainsDesc"), icon: <GlobalOutlined />, path: "/yakou-panel/domains" },
  ];
  return <div className="yk-material-page">
    <header className="yk-material-hero"><div><div className="yk-eyebrow">YAKOUPANEL / SECURITY</div><h1>yakouShield 360</h1><p>{t("yakou.clientShieldDesc")}</p></div><ShieldCheckOutlined /></header>
    <Alert showIcon type={caps.data?.security_enabled === false ? "warning" : "info"} message={caps.isLoading ? t("yakou.checking") : caps.isError || !caps.data ? t("yakou.statusUnavailable") : caps.data?.security_enabled === false ? t("yakou.shieldModuleOff") : t("yakou.shieldModuleOn")} description={t("yakou.shieldAdminOnly")} />
    <div className="yk-material-tools">{tools.map(tool => <Card key={tool.path} className="yk-material-module"><span className="yk-material-icon">{tool.icon}</span><h3>{tool.title}</h3><Typography.Paragraph type="secondary">{tool.body}</Typography.Paragraph><Link className="yk-material-action" to={tool.path}>{t("yakou.openTool")} <span aria-hidden="true">→</span></Link></Card>)}</div>
    <Card title={t("yakou.shieldDomains")} extra={<Button icon={<ReloadOutlined />} loading={q.isFetching} onClick={() => void q.refetch()}>{t("yakou.refresh")}</Button>}>
      {q.isError ? <Alert type="error" showIcon message={t("yakou.statusUnavailable")} /> : <Table<Domain> rowKey="id" size="middle" loading={q.isLoading} dataSource={q.items} scroll={{x: 540}} locale={{emptyText: <Empty description={t("yakou.noDomains")} />}} pagination={{current: page, pageSize, total:q.total, showSizeChanger:true, onChange: (next, size) => {setPage(size !== pageSize ? 1 : next); setPageSize(size);}}} columns={[
        { title: t("yakou.shieldDomains"), dataIndex: "name", render: (v: string, d: Domain) => <Link to={`/yakou-panel/domains/${encodeURIComponent(d.id)}`}>{v}</Link> },
        { title: "SSL", render: (_: unknown, d: Domain) => {const ssl = getSSLTag(d.ssl_state); return d.ssl_state ? <Tag color={ssl.color}>{ssl.label}</Tag> : <Tag>—</Tag>; } },
        { title: t("yakou.botSelection"), render: (_: unknown, d: Domain) => <Tag color={d.bot_challenge_include === true ? "blue" : undefined}>{d.bot_challenge_include === true ? t("yakou.selected") : d.bot_challenge_include === false ? t("yakou.notSelected") : "—"}</Tag> },
        { title: t("yakou.openTool"), render: (_: unknown, d: Domain) => <Space><Link to={`/yakou-panel/domains/${encodeURIComponent(d.id)}`} >{t("yakou.configure")}</Link><Link to={`/yakou-panel/domains/${encodeURIComponent(d.id)}/ssl`}>SSL</Link></Space> },
      ]} />}
      <Typography.Paragraph type="secondary" style={{marginTop: 12, marginBottom: 0}}>{t("yakou.botNote")}</Typography.Paragraph>
    </Card>
  </div>;
}
