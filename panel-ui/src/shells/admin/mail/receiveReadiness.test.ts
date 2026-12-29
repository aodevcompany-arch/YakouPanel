import { describe, expect, it } from "vitest";
import { receiveReadiness } from "./receiveReadiness";
const mailbox = { is_disabled: false, send_only: false };
const domain = { ownership_status: "verified", email_enabled: true, mail_provider: "yakoupanel" };
describe("Mail PRO receive readiness", () => {
  it("flags disabled and send-only accounts", () => {
    expect(receiveReadiness({...mailbox, is_disabled:true}, domain).label).toBe("Disabled");
    expect(receiveReadiness({...mailbox, send_only:true}, domain).label).toBe("Send only");
  });
  it("flags missing domain, verification, disabled and remote routing", () => {
    expect(receiveReadiness(mailbox).label).toBe("Domain not loaded");
    expect(receiveReadiness(mailbox, {...domain, ownership_status:"pending"}).label).toBe("Verify domain");
    expect(receiveReadiness(mailbox, {...domain, email_enabled:false}).label).toBe("Mail disabled");
    expect(receiveReadiness(mailbox, {...domain, mail_provider:"external"}).label).toBe("External mail");
  });
  it("never equates eligibility with successful delivery", () => {
    expect(receiveReadiness(mailbox, domain).label).toBe("Eligible — test SMTP");
    expect(receiveReadiness(mailbox, {...domain, email_enabled:undefined}).label).toBe("Configuration unknown");
  });
});
