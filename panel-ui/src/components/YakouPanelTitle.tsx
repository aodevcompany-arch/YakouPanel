// YakouPanelTitle — brand lockup (SVG logo + wordmark) at the top of the Sider.
//
// The SVG swaps between light/dark variants to stay legible against the
// current sider background. Operator branding (M28) overrides both the
// logo source and the wordmark text via useBranding; empty brand text
// falls back to "YakouPanel".
import { Typography } from "antd";
import { useThemeMode } from "../theme/ThemeModeContext";
import { logoURL, useBranding } from "../hooks/useBranding";

interface YakouPanelTitleProps {
  collapsed?: boolean;
  text?: string;
  /** Show the wordmark next to the logo. Defaults to true.
   * YakouPanelHeader passes false below sm so the logo alone keeps the
   * header readable on xs phones. */
  showWordmark?: boolean;
}

export function YakouPanelTitle({
  collapsed = false,
  text,
  showWordmark = true,
}: YakouPanelTitleProps) {
  const { mode } = useThemeMode();
  const { brandText, hasLogoLight, hasLogoDark } = useBranding();
  const variant: "light" | "dark" = mode === "dark" ? "dark" : "light";
  const src = logoURL(variant, variant === "dark" ? hasLogoDark : hasLogoLight);
  const label = text || brandText || "yakouPanel";

  return (
    <div className="yk-brand" style={{ display: "flex", alignItems: "center", gap: 10 }}>
      <img
        src={src}
        alt={label || "yakouPanel"}
        style={{ height: 32, width: "auto", flexShrink: 0 }}
      />
      {!collapsed && showWordmark && (
        <Typography.Title level={2} style={{ margin: 0 }}>
          {label || "yakouPanel"}
        </Typography.Title>
      )}
    </div>
  );
}
