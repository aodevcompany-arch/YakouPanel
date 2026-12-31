// MyProfileUsageCard — M18 live resource usage for the signed-in user, shown as
// a row of small metric cards. Hits GET /api/v1/users/:id/usage which returns
// { effective, current }. effective is the resolved limits (always present),
// current is the agent's live report (may be absent). Polls every 65s (native server cache: 60s).
import { Card, Col, Progress, Row, Typography } from "antd";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  HddOutlined,
  DatabaseOutlined,
  ThunderboltOutlined,
  AppstoreLayoutOutlined,
  DownloadOutlined,
  UploadOutlined,
} from "@icons";

import { apiClient } from "../../apiClient";
import { humanBytes } from "../../utils/bytes";
import { shortDateTime } from "../../utils/datetime";
import { estimateCPU, type CPUSample } from "../../utils/yakouCPU";

type Effective = {
  DiskQuotaMB: number;
  CPUQuotaPercent: number;
  MemoryLimitMB: number;
  IOReadMbps: number;
  IOWriteMbps: number;
  MaxTasks: number;
};

type Current = {
  disk?: { used_kb: number; limit_kb: number };
  memory?: { current_bytes: number; max_bytes: number };
  cpu?: { usage_nsec: number; quota_percent: number };
  tasks?: { current: number; max: number };
  io?: { read_bytes: number; write_bytes: number };
};

type UsageResponse = {
  user_id: string;
  effective: Effective;
  current?: Current;
  // Home-directory usage from the Disk Usage snapshot (an actual `du`).
  // Present only once a snapshot exists; preferred over current.disk.used_kb
  // because the POSIX quota is absent (0 B) or over-reports the home dir.
  disk_used?: { bytes: number; source: string; computed_at?: string };
};

function MetricCard({
  icon,
  color,
  label,
  value,
  pct,
  hint,
}: {
  icon: ReactNode;
  color: string;
  label: string;
  value: string;
  pct?: number;
  hint?: string;
}) {
  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <div
          style={{
            flex: "0 0 auto",
            width: 36,
            height: 36,
            borderRadius: 10,
            background: `${color}22`,
            color,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontSize: 16,
          }}
        >
          {icon}
        </div>
        <div style={{ minWidth: 0 }}>
          <div style={{ color, fontSize: 12, fontWeight: 600 }}>{label}</div>
          <div style={{ fontSize: 15, fontWeight: 700, lineHeight: 1.2 }} title={hint}>
            {value}
          </div>
        </div>
      </div>
      {pct != null && (
        <Progress
          percent={pct}
          status={pct >= 95 ? "exception" : "active"}
          showInfo={false}
          size="small"
          style={{ marginTop: 8, marginBottom: 0 }}
        />
      )}
    </div>
  );
}

export function MyProfileUsageCard({ userId, compact = false }: { userId: string; compact?: boolean }) {
  const { t } = useTranslation();
  const [data, setData] = useState<UsageResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cpu, setCpu] = useState<number | undefined>();

  useEffect(() => {
    let alive = true;
    let previous: CPUSample | undefined;
    let busy = false;
    setData(null); setError(null); setCpu(undefined);
    const fetch = async () => {
      if (busy) return;
      busy = true;
      try {
        const resp = await apiClient.get<UsageResponse>(`/users/${userId}/usage`);
        if (alive) {
          if (resp.data.user_id !== userId) {
            previous = undefined; setCpu(undefined); setData(null); setError("unavailable"); return;
          }
          const usage = resp.data.current?.cpu?.usage_nsec;
          const time = performance.now();
          // The native endpoint caches agent samples for 60s. This is an
          // estimate over consecutive polls, NOT an instantaneous host CPU %.
          if (typeof usage === "number" && Number.isFinite(usage) && usage >= 0) {
            setCpu(estimateCPU(previous, { time, usage }));
            previous = { time, usage };
          } else { previous = undefined; setCpu(undefined); }
          setData(resp.data);
          setError(null);
        }
      } catch (err) {
        if (alive) {
          previous = undefined; setCpu(undefined);
          setError(
            (err as { response?: { data?: { error?: string } } }).response?.data?.error ?? "unavailable",
          );
        }
      } finally { busy = false; }
    };
    fetch();
    const id = setInterval(fetch, 65_000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [userId]);

  if (error || !data || data.user_id !== userId) {
    return (
      <Typography.Text type="secondary">
        {error ? t("yakou.usageUnavailable", "Usage data is currently unavailable.") : t("yakou.loading", "Loading…")}
      </Typography.Text>
    );
  }

  const { effective, current } = data;

  // Prefer the Disk Usage snapshot's `du` bytes (consistent with the Disk
  // Usage page); fall back to the live POSIX quota when no snapshot exists.
  const diskUsed = data.disk_used ? data.disk_used.bytes : current?.disk ? current.disk.used_kb * 1024 : undefined;
  // The snapshot figure is as-of the last Disk Usage refresh, not live — say so.
  const diskHint = data.disk_used?.computed_at
    ? `Home usage measured ${shortDateTime(data.disk_used.computed_at)}`
    : undefined;
  const diskLimitKB =
    (current?.disk?.limit_kb ?? 0) > 0 ? (current?.disk?.limit_kb ?? 0) : effective.DiskQuotaMB * 1024;
  const diskLimit = diskLimitKB * 1024;
  const memUsed = current?.memory?.current_bytes;
  const memLimit = current?.memory?.max_bytes ?? effective.MemoryLimitMB * 1024 * 1024;

  const pctOf = (used: number | undefined, limit: number) =>
    used != null && limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : undefined;
  const usedOf = (used: number | undefined, limit: number) =>
    used == null ? `—${limit > 0 ? ` / ${humanBytes(limit)}` : ""}` : limit > 0 ? `${humanBytes(used)} / ${humanBytes(limit)}` : `${humanBytes(used)} · ∞`;

  const cpuValue =
    effective.CPUQuotaPercent > 0
      ? `${(effective.CPUQuotaPercent / 100).toFixed(1)} cores`
      : "Unlimited";
  const procValue = current?.tasks
    ? `${current.tasks.current}${current.tasks.max ? ` / ${current.tasks.max}` : ""}`
    : effective.MaxTasks > 0
      ? `Limit ${effective.MaxTasks}`
      : "Unlimited";
  const ioReadValue = effective.IOReadMbps > 0 ? `${effective.IOReadMbps} MB/s` : "Unlimited";
  const ioWriteValue = effective.IOWriteMbps > 0 ? `${effective.IOWriteMbps} MB/s` : "Unlimited";

  const metrics = [
    { icon: <HddOutlined />, color: "#1677ff", label: t("yakou.disk", "Disk usage"), value: usedOf(diskUsed, diskLimit), pct: pctOf(diskUsed, diskLimit), hint: diskHint },
    { icon: <DatabaseOutlined />, color: "#9254de", label: t("yakou.ram", "RAM usage"), value: usedOf(memUsed, memLimit), pct: pctOf(memUsed, memLimit) },
    { icon: <ThunderboltOutlined />, color: "#52c41a", label: t("yakou.cpuQuota", "CPU quota"), value: cpuValue },
    { icon: <ThunderboltOutlined />, color: "#2563eb", label: t("yakou.cpuEstimate", "CPU use (estimated)"), value: cpu == null ? "—" : `${cpu.toFixed(1)}%`, pct: cpu != null && effective.CPUQuotaPercent > 0 ? pctOf(cpu, effective.CPUQuotaPercent) : undefined, hint: t("yakou.cpuHint", "Average between samples; 100% equals one CPU core. Cached readings may vary.") },
    { icon: <AppstoreLayoutOutlined />, color: "#fa8c16", label: t("yakou.processes", "Processes"), value: procValue },
    { icon: <DownloadOutlined />, color: "#13c2c2", label: t("yakou.ioRead", "I/O read limit"), value: ioReadValue },
    { icon: <UploadOutlined />, color: "#eb2f96", label: t("yakou.ioWrite", "I/O write limit"), value: ioWriteValue },
  ];

  return (
    <Card title={t("yakou.resourceUsage", "Account resource usage")} size="small">
      <Row gutter={[12, 24]}>
        {metrics.map((m) => (
          <Col xs={24} sm={compact ? 24 : 8} lg={compact ? 24 : 8} key={m.label}>
            <MetricCard {...m} />
          </Col>
        ))}
      </Row>
      <Typography.Paragraph type="secondary" style={{ fontSize: 11, margin: "12px 0 0" }}>{t("yakou.usageNote", "Account-only readings. CPU estimate updates after two polls (~65 seconds); — means no measurement. Quota is not server load.")}</Typography.Paragraph>
    </Card>
  );
}
