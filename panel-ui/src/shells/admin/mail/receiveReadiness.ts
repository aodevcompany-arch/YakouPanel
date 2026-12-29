// Configuration readiness, NOT a network or delivery test. Unknown never means OK.
import type { Domain } from "../../../components/domains/types";
import type { Mailbox } from "../../../hooks/useMailboxes";

type Result = { label: string; color: string; action?: "mailbox" | "domain" };
export function receiveReadiness(mailbox: Pick<Mailbox, "is_disabled" | "send_only">, domain?: Pick<Domain, "ownership_status" | "email_enabled" | "mail_provider">): Result {
  if (mailbox.is_disabled === true) return { label: "Disabled", color: "red", action: "mailbox" };
  if (mailbox.send_only === true) return { label: "Send only", color: "orange", action: "mailbox" };
  if (!domain) return { label: "Domain not loaded", color: "default", action: "domain" };
  if (domain.email_enabled === false) return { label: "Mail disabled", color: "red", action: "domain" };
  if (domain.mail_provider && domain.mail_provider !== "yakoupanel") return { label: "External mail", color: "blue", action: "domain" };
  if (domain.ownership_status !== "verified") return { label: "Verify domain", color: "orange", action: "domain" };
  if (mailbox.is_disabled !== false || mailbox.send_only !== false || domain.email_enabled !== true) return { label: "Configuration unknown", color: "default" };
  return { label: "Eligible — test SMTP", color: "green" };
}
