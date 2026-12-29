import { Alert, Card, Col, Row, Space, Typography } from "antd";
import { Link } from "react-router";
import { LifeBuoyOutlined } from "@icons";
import { useServiceInfo } from "../../../useServiceInfo";
import { CliOnlyRunbooks } from "./CliOnlyRunbooks";

const topics = [
 { title: "Server health", body: "Inspect services, CPU, memory and storage.", to: "/yakou-admin/server-status" },
 { title: "SSL certificates", body: "Review expiry, DNS and certificate status.", to: "/yakou-admin/ssl" },
 { title: "Security center", body: "Review protection and security events.", to: "/yakou-admin/security" },
 { title: "Backups", body: "Verify backup destinations and recovery points.", to: "/yakou-admin/backups" },
];
export const SupportPage = () => {
 const { data } = useServiceInfo();
 return <div className="yk-material-page"><div className="yk-material-hero"><div><h1>yakouPanel Help Center</h1><p>Local troubleshooting and recovery tools.</p></div><LifeBuoyOutlined /></div>
 <Row gutter={[16,16]}>{topics.map(x => <Col key={x.to} xs={24} sm={12} xl={6}><Card title={x.title}><Typography.Paragraph>{x.body}</Typography.Paragraph><Link to={x.to}>Open tool →</Link></Card></Col>)}</Row>
 <Alert type="info" showIcon message="Private by default" description="Diagnostics are kept on your server. Contact your hosting provider if you need assistance. No external support chat or diagnostic upload is started from this page." />
 {!data?.demo?.enabled && <Card title="Local diagnostics"><Space direction="vertical"><Typography.Text code copyable>yakou panel-cert status</Typography.Text><Typography.Text code copyable>yakou repair --diagnose</Typography.Text><Typography.Text type="secondary">Run from SSH. Review results before sharing them.</Typography.Text></Space></Card>}
 {!data?.demo?.enabled && <CliOnlyRunbooks />}</div>;
};
