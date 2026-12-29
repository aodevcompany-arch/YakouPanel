// M45 root web terminal (ADR-0096). xterm.js ↔ WSS ↔ panel-api ↔
// root PTY broker. Off by default; this page shows enable-instructions
// when the gate is closed. Every byte of an open session is recorded
// server-side to /var/log/yakoupanel/terminal/<id>.cast.
import { useTranslation } from "react-i18next";
import { useEffect, useRef, useState } from "react";
import { Alert, Button, Card, Result, Spin, Tag, Typography } from "antd";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";

import { apiClient } from "../../../apiClient";
import { useRootTerminalEnabled } from "../../../hooks/useRootTerminalEnabled";

// Wire opcodes — must match panel-api terminal.go / agent terminal_pty.go.
const OP_STDOUT = 0x00;
const OP_STDIN = 0x01;
const OP_RESIZE = 0x02;
const OP_EXIT = 0x03;

type MintResponse = { token: string; websocket_url: string; expires_at: string };

function frame(op: number, payload: Uint8Array): Uint8Array {
  const out = new Uint8Array(payload.length + 1);
  out[0] = op;
  out.set(payload, 1);
  return out;
}

export function AdminTerminal() {
  const { t } = useTranslation();
  const gate = useRootTerminalEnabled();
  const hostRef = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<"idle" | "connecting" | "open" | "closed" | "error">("idle");
  const [errMsg, setErrMsg] = useState<string>("");
  const [attempt, setAttempt] = useState(0);
  const retries = useRef(0);

  useEffect(() => {
    if (!gate.enabled || !hostRef.current) return;
    let disposed = false;
    let ws: WebSocket | null = null;
    let failed = false;
    let opened = false;
    let retryTimer: number | undefined;
    let connectTimer: number | undefined;
    const clearConnectTimer = () => window.clearTimeout(connectTimer);
    const connectionFailed = () => {
      if (disposed || failed) return;
      failed = true;
      clearConnectTimer();
      setStatus("error");
      if (!opened && retries.current < 2) {
        retries.current += 1;
        setErrMsg(`WebSocket error — retry ${retries.current}/2 with a fresh session.`);
        retryTimer = window.setTimeout(() => setAttempt((n) => n + 1), 1200 * retries.current);
      } else {
        setErrMsg("WebSocket error — sign in again. Enable two-factor authentication if your public IP changes between connections. Use Reconnect or run the server diagnostic over SSH.");
      }
      try { ws?.close(); } catch { /* already closed */ }
    };
    const term = new Terminal({
      cursorBlink: true,
      fontFamily: "Menlo, Consolas, 'DejaVu Sans Mono', monospace",
      fontSize: 13,
      theme: { background: "#0b0e14" },
      scrollback: 5000,
    });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(hostRef.current);
    fit.fit();

    const enc = new TextEncoder();
    const dec = new TextDecoder();

    (async () => {
      setStatus("connecting");
      setErrMsg("");
      try {
        const { data } = await apiClient.post<MintResponse>("/admin/terminal/session");
        if (disposed) return;
        const url = new URL(data.websocket_url);
        url.searchParams.set("cols", String(term.cols));
        url.searchParams.set("rows", String(term.rows));
        ws = new WebSocket(url.toString());
        ws.binaryType = "arraybuffer";
        connectTimer = window.setTimeout(connectionFailed, 12000);

        ws.onopen = () => {
          if (disposed || failed) return;
          opened = true;
          clearConnectTimer();
          setStatus("open");
          term.focus();
        };
        ws.onmessage = (ev) => {
          const buf = new Uint8Array(ev.data as ArrayBuffer);
          if (buf.length < 1) return;
          const op = buf[0];
          const body = buf.subarray(1);
          if (op === OP_STDOUT) {
            term.write(dec.decode(body));
          } else if (op === OP_EXIT) {
            term.write("\r\n\x1b[33m[session ended]\x1b[0m\r\n");
            setStatus("closed");
            ws?.close();
          }
        };
        ws.onerror = connectionFailed;
        ws.onclose = () => {
          clearConnectTimer();
          if (disposed || failed) return;
          if (!opened) connectionFailed();
          else setStatus("closed");
        };

        term.onData((d) => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(frame(OP_STDIN, enc.encode(d)));
          }
        });
        term.onResize(({ cols, rows }) => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(frame(OP_RESIZE, enc.encode(JSON.stringify({ cols, rows }))));
          }
        });
      } catch (e: unknown) {
        if (disposed) return;
        const er = e as { response?: { status?: number; data?: { error?: string; detail?: string } } };
        setStatus("error");
        setErrMsg(
          er.response?.data?.error === "root_terminal_disabled"
            ? "Enable Root Terminal in Server Settings."
            : er.response?.data?.detail ?? er.response?.data?.error ?? "Failed to start session. Sign in again or check the server.",
        );
      }
    })();

    const onWinResize = () => {
      try {
        fit.fit();
      } catch {
        /* element gone */
      }
    };
    window.addEventListener("resize", onWinResize);

    return () => {
      disposed = true;
      clearConnectTimer();
      window.clearTimeout(retryTimer);
      window.removeEventListener("resize", onWinResize);
      try {
        ws?.close();
      } catch {
        /* noop */
      }
      term.dispose();
    };
  }, [gate.enabled, attempt]);

  if (gate.isLoading) {
    return (
      <div style={{ display: "flex", justifyContent: "center", padding: 48 }}>
        <Spin />
      </div>
    );
  }

  if (!gate.enabled) {
    return (
      <Result
        status="warning"
        title={t("adminterminal.root_terminal_is_disabled")}
        subTitle="This is a true unrestricted root shell and is off by default. Enable it in Server Settings → root_terminal_enabled. Every session is fully recorded."
      />
    );
  }

  return (
    <Card
      title={
        <Typography.Text strong>
          Root Terminal <Typography.Text type="secondary">— uid 0</Typography.Text>
        </Typography.Text>
      }
      extra={<div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}><Tag color={status === "open" ? "green" : status === "connecting" ? "blue" : status === "error" ? "red" : "default"}>{status === "open" ? "Connected" : status === "connecting" ? "Connecting" : status === "error" ? "Connection failed" : "Disconnected"}</Tag><Button type="primary" disabled={status === "connecting" || status === "open"} onClick={() => { retries.current = 0; setErrMsg(""); setAttempt((n) => n + 1); }}>Reconnect</Button></div>}
      styles={{ body: { padding: 0 } }}
    >
      <Alert
        type="error"
        showIcon
        banner
        message={t("adminterminal.root_shell_every_keystroke_and_all_output_is")}
      />
      {status === "error" && (
        <Alert type="error" showIcon style={{ margin: 12 }} message={errMsg} />
      )}
      <div
        ref={hostRef}
        style={{ height: "70vh", background: "#0b0e14", padding: 8 }}
        data-testid="root-terminal"
      />
    </Card>
  );
}
