import { useEffect, useRef } from "react";
import { apiClient } from "../../apiClient";
import { mountInstaller } from "./installer-ui.mjs";
import "./installer.css";

// Place this component and the .mjs/.css files in the panel's
// src/shells/shared/ directory, then register it in the existing protected
// Applications route. No login or authorization bypass is introduced.
export function YakouNextInstaller() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    return mountInstaller(ref.current, apiClient);
  }, []);
  return <div ref={ref} />;
}
