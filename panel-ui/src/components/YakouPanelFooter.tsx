// yakouPanel presentation. The corresponding source and license remain available.
import { Layout, theme } from "antd";
import { useTranslation } from "react-i18next";
import { useBranding } from "../hooks/useBranding";

export function YakouPanelFooter() {
  const { t } = useTranslation();
  const { token } = theme.useToken();
  const { brandText } = useBranding();
  return <Layout.Footer className="yakou-footer yk-clean-footer" style={{background:token.colorBgLayout,color:token.colorTextSecondary}}>
    <div className="yk-footer-brand"><span className="yk-footer-mark" aria-hidden="true">Y</span><strong>{brandText}</strong><span className="yk-footer-divider"/><span>{t("yakou.footerTagline", "Hosting control panel")}</span></div>
    <div className="yk-footer-links"><a href="/yakou-source.tar.gz">{t("yakou.source", "Source code")}</a><a href="/yakou-legal.html" target="_blank" rel="noreferrer">{t("yakou.legal", "Legal & licenses")}</a><span className="yk-version">V2.0 RC1 · UNIFIED NATIVE · CORE 1.5</span></div>
  </Layout.Footer>;
}
