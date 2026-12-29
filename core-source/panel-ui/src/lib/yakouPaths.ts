// Public workspace names; keep the original Kratos return-url allowlist intact.
export function workspacePath(path: string): string {
  return path.replace(/^\/(?:yakoupanel|jabali)-(admin|panel)(?=\/|[?#]|$)/, "/yakou-$1");
}
export function authReturnPath(path: string): string {
  return path.replace(/^\/yakou-(admin|panel)(?=\/|[?#]|$)/, "/yakoupanel-$1");
}
