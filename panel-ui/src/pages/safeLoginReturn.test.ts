import { describe, expect, it } from "vitest";
import { safeLoginReturn } from "./safeLoginReturn";
const origin = "https://panel.example.com:8443";
describe("safe post-login destination", () => {
  it.each([null, "//evil.example", "/\\evil.example", "/\t/evil.example", "https://evil.example", "javascript:alert(1)", "/a/..//evil.example"])("rejects %s", value => expect(safeLoginReturn(value, origin)).toBeNull());
  it.each(["/yakou-admin/profile?tab=security", "/yakou-panel/files#root"])("keeps %s", value => expect(safeLoginReturn(value, origin)).toBe(value));
});
