import { describe, expect, it } from "vitest";
import { authReturnPath, workspacePath } from "./yakouPaths";
describe("yakou workspace routing", () => {
  it.each(["/yakoupanel-admin", "/yakoupanel-panel", "/yakoupanel-admin/users?tab=sessions#row", "/yakoupanel-panel/profile?flow=123"])("round trips %s", path => {
    expect(workspacePath(path)).toMatch(/^\/yakou-/);
    expect(authReturnPath(workspacePath(path))).toBe(path);
  });
  it.each(["/yakoupanel-adminer/", "/api/v1/me", "/.ory/self-service/login", "/etc/yakoupanel-panel/", "https://example.com/yakoupanel-panel/", "//example.com/yakoupanel-admin", "/yakoupanel-panel.local"])("does not rewrite %s", path => {
    expect(workspacePath(path)).toBe(path);
    expect(authReturnPath(path)).toBe(path);
  });
});
