// AdminLayout.tsx — chrome for the admin shell.
//
// Full-width Header on top (brand + search + user menu), then either
// a persistent <Sider> (≥lg / 992px) or an off-canvas <Drawer> (<lg)
// that the header's hamburger button opens. See ADR-0046.
import { useEffect, useState } from "react";
import { LeftOutlined, RightOutlined } from "@icons";
import { Drawer, Grid, Layout, Menu, Tooltip, theme, type MenuProps } from "antd";
import { Outlet, useLocation, useNavigate } from "react-router";

import { useServerCapabilities } from "../hooks/useServerCapabilities";
import { useNavCounts, navCountForKey } from "../hooks/useNavCounts";
import { navLabelWithBadge } from "./navBadge";
import { DRStandbyBanner } from "../components/DRStandbyBanner";
import { YakouToolCenter } from "../components/YakouToolCenter";
import { YakouPanelFooter } from "../components/YakouPanelFooter";
import { YakouPanelHeader } from "../components/YakouPanelHeader";
import { YakouPanelTitle } from "../components/YakouPanelTitle";
import { useTranslation } from "react-i18next";

import { adminNav, selectedNavKey } from "../nav";
import { BreadcrumbProvider } from "../components/admin/BreadcrumbContext";
import { RouteBreadcrumb } from "../components/admin/RouteBreadcrumb";
import { QuickStartModal } from "./admin/QuickStartModal";

const { Sider, Content } = Layout;

export function AdminLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const { token } = theme.useToken();
  const screens = Grid.useBreakpoint();
  // screens.lg is undefined on the first render before AntD measures the
  // viewport. Fall back to window.innerWidth so mobile users see the
  // hamburger on initial paint rather than the desktop Sider.
  const isDesktop = screens.lg ?? (typeof window !== "undefined" ? window.innerWidth >= 992 : true);

  // M48: hide the Docker Apps nav entry until the operator opts in
  // via Server Settings -> Apps. /me/server-capabilities is cached
  // per-session; UI ergonomics outweigh staleness here.
  const { data: caps } = useServerCapabilities();
  // GH #1478: side-nav badge counts (fleet-wide / admin scope).
  const { data: navCounts } = useNavCounts("admin");
  // M353 Phase 1 (GH #353): hide a module's nav entry when it's disabled.
  // Module flags default on (undefined/loading = shown) so an upgraded install
  // and the brief pre-caps render never flash-hide a real feature.
  const visibleNav = adminNav.filter((n) => {
    if (n.key === "docker-apps") return !!caps?.docker_marketplace_enabled;
    // GH #515: default-off module — hide until explicitly enabled (like docker-apps).
    if (n.key === "terminal") return !!caps?.root_terminal_enabled;
    // GH #1184: default-off admin File Manager — hide until enabled.
    if (n.key === "admin-files") return !!caps?.admin_file_manager_enabled;
    if (n.key === "mail") return caps?.mail_enabled !== false;
    if (n.key === "dns") return caps?.dns_enabled !== false;
    if (n.key === "security") return caps?.security_enabled !== false;
    if (n.key === "api-tokens") return caps?.api_enabled !== false;
    return true;
  });

  const selected = selectedNavKey(visibleNav, location.pathname);

  // Light mode: explicit Tailwind gray-50 / gray-100 per operator request
  // so the sidebar sits a shade paler than the main card surface and the
  // active menu row reads slightly darker than the sidebar body. Dark
  // mode keeps the layout-bg token (it already pairs well with the
  // algorithm-derived itemSelectedBg).
  // siderBg follows colorBgLayout in both modes so the operator page/sidebar
  // chrome color (GH #435) applies; muiTheme sets the light default + override.
  const siderBg = "#0f172a";
  // nav.label / nav.description hold i18n keys (see src/locales/en/common.json).
  const { t } = useTranslation();

  // Single source of truth for the menu items — used by both <Sider>
  // and <Drawer> so the two shell variants stay in lock-step.
  const leafItems: NonNullable<MenuProps["items"]> = visibleNav.map((n) => ({
        key: n.key, icon: n.icon, label: navLabelWithBadge(isDesktop && n.description ? <Tooltip title={t(n.description)} placement="right" mouseEnterDelay={0.4}><span>{t(n.label)}</span></Tooltip> : t(n.label), navCountForKey(navCounts, n.key)), onClick: () => { navigate(n.path); setDrawerOpen(false); },
  }));
  const categories = [
    { label: "yakou.navBusiness", keys: ["users","packages","yakou-resellers","yakou-tenant-suite","yakou-app-center"] },
    { label: "yakou.navHosting", keys: ["domains","databases","mail","dns","ssl","applications","docker-apps","php-pools","cron","admin-files"] },
    { label: "yakou.navInfrastructure", keys: ["server-status","ips","cache","security","backups","logs","terminal"] },
    { label: "yakou.navOperations", keys: ["settings","notifications","updates","automation","api-tokens","migrations","support"] },
  ];
  const grouped: NonNullable<MenuProps["items"]> = [];
  const dashboard = leafItems.find(n => n?.key === "dashboard"); if (dashboard) grouped.push(dashboard);
  const used = new Set<string>(["dashboard"]);
  for (const group of categories) {
    const children = group.keys.flatMap(key => { const item = leafItems.find(n => n?.key === key); if (!item) return []; used.add(key); return [item]; });
    if (children.length) grouped.push({ type: "group", key: group.label, label: t(group.label), children });
  }
  grouped.push(...leafItems.filter(n => n && !used.has(String(n.key))));
  const menu = (
    <Menu
      mode="inline"
      theme="dark"
      className="yakou-admin-menu"
      selectedKeys={selected ? [selected] : []}
      style={{ border: "none", background: siderBg }}
      items={isDesktop && collapsed ? leafItems : grouped}
    />
  );

  // Close the drawer on every route change — covers not just menu
  // clicks but also back-button / programmatic navigation.
  useEffect(() => {
    setDrawerOpen(false);
  }, [location.pathname]);

  return (
    // GH #1066: desktop keeps the fixed app-shell (header + sidebar pinned, only
    // Content scrolls). On mobile that pins the version footer to the bottom of a
    // viewport-height scroll box, eating screen space on short pages — so mobile
    // uses natural document scroll (minHeight) and the footer flows after content.
    <Layout className="yakou-shell yakou-admin" style={isDesktop ? { height: "100vh", overflow: "hidden" } : { minHeight: "100dvh" }}>
      <YakouPanelHeader
        showMenuButton={!isDesktop}
        onMenuClick={() => setDrawerOpen(true)}
        searchNav={visibleNav}
      />
      {/* Row sized to the viewport minus the 64px header, so the sidebar +
          header stay fixed and only the Content region scrolls (desktop only). */}
      <Layout style={isDesktop ? { height: "calc(100vh - 64px)" } : undefined}>
        {isDesktop ? (
          <Sider
            className="yakou-sider"
            theme="dark"
            width={264}
            breakpoint="lg"
            collapsedWidth="64"
            collapsible
            collapsed={collapsed}
            onCollapse={setCollapsed}
            trigger={
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  width: "100%",
                  height: "100%",
                  color: token.colorTextSecondary,
                  background: siderBg,
                }}
              >
                {collapsed ? <RightOutlined /> : <LeftOutlined />}
              </div>
            }
            style={{
              background: siderBg,
              paddingTop: 16,
              paddingInline: 8,
              // Fills the fixed-height row; its inner div scrolls a long menu.
              // The row doesn't scroll, so the sidebar stays put while Content
              // scrolls independently.
              height: "100%",
              overflow: "hidden",
            }}
          >
            <div
              style={{
                height: "100%",
                overflowY: "auto",
                overflowX: "hidden",
                paddingBottom: 48,
              }}
            >
              {menu}
            </div>
          </Sider>
        ) : drawerOpen ? (
          <Drawer
            open
            onClose={() => setDrawerOpen(false)}
            placement="left"
            width={256}
            closable
            title={<YakouPanelTitle />}
            // GH #1066: mount the nav Drawer only while open, so on dismiss it
            // unmounts on the same tick — no leave animation holding AntD v6's
            // residual full-viewport `position: fixed` .ant-drawer portal in
            // the DOM (#1250), which also removes the ~1s that animation kept
            // the mobile layout's bottom space reserved. Slide-in on open is
            // preserved. destroyOnHidden stays as a belt-and-braces net.
            // See UserLayout for the reproduced detail.
            destroyOnHidden
            styles={{
              body: { padding: 8, background: siderBg },
              header: { background: token.colorBgContainer },
            }}
          >
            {menu}
          </Drawer>
        ) : null}
        <Layout style={isDesktop ? { height: "100%", overflowY: "auto" } : undefined}>
          <Content
            style={{
              // Extra top gap so the page heading breathes away from
              // the header's bottom border. Horizontal + bottom stay
              // at the baseline gutter.
              padding: screens.md ? "20px 24px 24px" : "14px 12px 12px",
              // minWidth:0 lets this flex child shrink instead of forcing
              // the page wider than the viewport; overflowX hidden is the
              // backstop so a single wide element can't sideways-scroll the
              // whole page on mobile (tables keep their own inner scroll).
              minWidth: 0,
              overflowX: "hidden",
            }}
          >
            <DRStandbyBanner />
            <BreadcrumbProvider>
              <RouteBreadcrumb nav={adminNav} homePath="/yakou-admin/dashboard" homeLabel="Dashboard" />
              {location.pathname.replace(/\/$/, "") === "/yakou-admin/dashboard" && <YakouToolCenter nav={visibleNav} admin={true} />}
              <Outlet />
            </BreadcrumbProvider>
            <QuickStartModal />
          </Content>
          <YakouPanelFooter />
        </Layout>
      </Layout>
    </Layout>
  );
}
