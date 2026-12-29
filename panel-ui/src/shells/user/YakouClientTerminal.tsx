import { Alert, Button, Card, Descriptions, Space, Tag, Typography } from "antd";
import { KeyOutlined, ReloadOutlined, SquareTerminalOutlined } from "@icons";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { getMySSHForwarding, getSSHConnection } from "../../apiClient";

// The upstream browser terminal is admin/root-only. Never mint its tokens here.
// The tenant's SSH shell is granted by their hosting plan; use the existing SSH
// server and native client, with no passwords/keys collected by the panel.
export function YakouClientTerminal() {
  const { t } = useTranslation();
  const policy = useQuery({queryKey:["me-ssh-forwarding"], queryFn:getMySSHForwarding, retry:false});
  const connection = useQuery({queryKey:["ssh-connection"], queryFn:getSSHConnection, retry:false});
  const enabled = policy.isSuccess && policy.data?.ssh_enabled === true;
  const conn = connection.isSuccess ? connection.data : undefined;
  const command = enabled ? conn?.command : undefined;
  const ready = !!command;
  const loading = policy.isLoading || connection.isLoading;
  return <div className="yk-material-page">
    <header className="yk-material-hero yk-terminal-hero"><div><div className="yk-eyebrow">YAKOUPANEL / SSH</div><h1>{t("yakou.clientTerminal")}</h1><p>{t("yakou.clientTerminalDesc")}</p></div><SquareTerminalOutlined /></header>
    <Alert showIcon type={policy.isError || connection.isError ? "warning" : enabled ? "info" : "warning"} message={loading ? t("yakou.checking") : policy.isError || connection.isError ? t("yakou.statusUnavailable") : enabled ? t("yakou.sshGranted") : t("yakou.sshDenied")} description={t("yakou.nativeSSHNote")} />
    <Card title={t("yakou.connectionDetails")} extra={<Button icon={<ReloadOutlined />} loading={policy.isFetching || connection.isFetching} onClick={() => {void policy.refetch(); void connection.refetch();}}>{t("yakou.refresh")}</Button>}>
      <Descriptions column={{xs:1,sm:2,md:3}} items={[{key:"host",label:"Host",children:conn?.host || "—"},{key:"port",label:"Port",children:conn?.port ?? "—"},{key:"user",label:t("yakou.account"),children:conn?.username || "—"}]} />
      <div className="yk-terminal-screen"><div className="yk-terminal-top"><span aria-hidden="true" className="yk-terminal-lights"><i/><i/><i/></span><span>SSH / OpenSSH</span><Tag color={ready ? "green" : undefined}>{ready ? t("yakou.sshGranted") : t("yakou.notAvailable")}</Tag></div><div className="yk-terminal-command"><span aria-hidden="true">$ </span>{command ? <Typography.Text copyable={{text:command}}>{command}</Typography.Text> : <span>{t("yakou.noCommand")}</span>}</div></div>
      <Typography.Paragraph type="secondary" style={{marginTop:16}}>{t("yakou.sshInstructions")}</Typography.Paragraph>
      <Space wrap><Link className="yk-material-action" to="/yakou-panel/ssh-keys"><KeyOutlined /> {t("yakou.manageKeys")}</Link><Link to="/yakou-panel/files">{t("nav.user.files")}</Link></Space>
    </Card>
  </div>;
}
