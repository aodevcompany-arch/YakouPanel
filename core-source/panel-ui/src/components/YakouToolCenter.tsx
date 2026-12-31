import { useState, useId, type CSSProperties } from "react";
import { Input, theme } from "antd";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import { SearchOutlined, TeamOutlined, PackageOpenOutlined, UserOutlined } from "@icons";
import { YakouIllustration } from "./YakouIllustration";
import type { NavItem } from "../nav";

type Group = { title: string; keys: string[]; tone: string };
const adminGroups: Group[] = [
  { title: "accounts", keys: ["users", "packages", "migrations"], tone: "blue" },
  { title: "hosting", keys: ["domains", "databases", "mail", "dns", "ssl", "applications", "docker-apps", "php-pools", "admin-files"], tone: "orange" },
  { title: "server", keys: ["server-status", "settings", "ips", "cache", "updates", "terminal", "logs", "cron"], tone: "teal" },
  { title: "security", keys: ["security", "backups", "automation", "api-tokens", "notifications", "support"], tone: "purple" },
];
const clientGroups: Group[] = [
  { title: "files", keys: ["files", "ftp-accounts", "disk-usage", "backups"], tone: "orange" },
  { title: "databases", keys: ["databases"], tone: "blue" },
  { title: "domains", keys: ["domains", "dns"], tone: "teal" },
  { title: "security", keys: ["yakou-shield", "ssl", "ssh-keys"], tone: "purple" },
  { title: "email", keys: ["mail"], tone: "purple" },
  { title: "software", keys: ["applications", "php-settings", "python-apps", "docker-apps"], tone: "blue" },
  { title: "advanced", keys: ["yakou-terminal", "cron", "logs", "api-tokens", "notifications"], tone: "teal" },
];
export function YakouToolCenter({ nav, admin }: { nav: NavItem[]; admin: boolean }) {
  const { t } = useTranslation();
  const { token } = theme.useToken();
  const [query, setQuery] = useState("");
  const [closed, setClosed] = useState<string[]>([]);
  const instanceId = useId();
  const normalized = query.trim().toLocaleLowerCase();
  const available = nav.filter(n => n.key !== "dashboard");
  const groups = admin ? adminGroups : clientGroups;
  const other = available.filter(n => !groups.some(g => g.keys.includes(n.key)));
  const allGroups = [...groups, { title: "other", keys: other.map(n => n.key), tone: "blue" }];
  const matches = (n: NavItem) => [t(n.label), n.key, n.description ? t(n.description) : ""].join(" ").toLocaleLowerCase().includes(normalized);
  const total = available.filter(matches).length;
  const allClosed = allGroups.filter(g => available.some(n => g.keys.includes(n.key))).every(g => closed.includes(g.title));
  return <section className="yakou-tools" style={{ "--yk-card": token.colorBgContainer, "--yk-text": token.colorText, "--yk-muted": token.colorTextSecondary, "--yk-border": token.colorBorderSecondary } as CSSProperties}>
    <div className="yk-welcome">
      <div><div className="yk-eyebrow">YAKOUPANEL / {admin ? "WHM" : "HOSTING"}</div>
      <h1>{t(admin ? "yakou.adminTitle" : "yakou.clientTitle", admin ? "Server administration" : "Hosting control center")}</h1>
      <p>{t(admin ? "yakou.adminSubtitle" : "yakou.clientSubtitle", admin ? "Manage accounts, services and server resources from one workspace." : "Everything you need to manage your hosting in one workspace.")}</p></div>
      <div className="yk-quick">
        {admin ? <><Link to="/yakou-admin/users?yakou_create=1"><TeamOutlined /> {t("yakou.createAccount", "Create a new account")}</Link><Link to="/yakou-admin/packages/create"><PackageOpenOutlined /> {t("yakou.createPackage", "Create package")}</Link></> : <Link to="/yakou-panel/profile"><UserOutlined /> {t("yakou.profile", "My profile")}</Link>}
      </div>
    </div>
    <div className="yk-directory-head"><h2>{t("yakou.toolDirectory", "Tools & services")}</h2><button type="button" className="yk-fold-all" onClick={() => setClosed(allClosed ? [] : allGroups.map(g => g.title))} disabled={!!normalized}>{allClosed ? t("yakou.expandAll", "Expand all") : t("yakou.collapseAll", "Collapse all")}</button></div>
    <div className="yk-search"><Input size="large" prefix={<SearchOutlined />} allowClear value={query} onChange={e => setQuery(e.target.value)} placeholder={t("yakou.search", "Search hosting tools...")} aria-label={t("yakou.search", "Search hosting tools...")} /><span>{total} {t("yakou.tools", "tools")}</span></div>
    {allGroups.map(g => {
      const items = g.keys.flatMap(key => available.filter(n => n.key === key && matches(n)));
      if (!items.length) return null;
      const expanded = !!normalized || !closed.includes(g.title);
      const groupId = `${instanceId}-${g.title}`;
      return <div className="yk-group" key={g.title} data-tone={g.tone}>
        <h3 className="yk-group-title"><button type="button" className="yk-group-toggle" aria-expanded={expanded} aria-controls={groupId} disabled={!!normalized} onClick={() => setClosed(prev => prev.includes(g.title) ? prev.filter(k => k !== g.title) : [...prev, g.title])}><span className="yk-dot" /><span className="yk-group-name">{t(`yakou.groups.${g.title}`, g.title)}</span><span className="yk-group-count">{items.length}</span><span className="yk-chevron" aria-hidden="true">⌄</span></button></h3>
        <div id={groupId} className="yk-grid" hidden={!expanded}>{items.map(n => <Link className="yk-tool" key={n.key} to={n.path} title={n.description ? t(n.description) : t(n.label)}><span className="yk-tool-icon" aria-hidden="true"><YakouIllustration tool={n.key} fallback={n.icon}/></span><span className="yk-tool-label">{t(n.label)}</span></Link>)}</div>
      </div>;
    })}
    {total === 0 && <div className="yk-empty">{t("yakou.noResults", "No matching tools")}</div>}
  </section>;
}
