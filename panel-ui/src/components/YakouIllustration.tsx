import type { ReactNode } from "react";

type Art = { color: string; light: string; content: ReactNode };
const art: Record<string, Art> = {
  folder: {color:"#d97706",light:"#fef3c7",content:<><path fill="#fbbf24" d="M6 13a4 4 0 0 1 4-4h12l5 5h11a4 4 0 0 1 4 4v19a4 4 0 0 1-4 4H10a4 4 0 0 1-4-4z"/><path fill="#f59e0b" d="M6 22h36l-4 15a4 4 0 0 1-4 4H10a4 4 0 0 1-4-4z"/><path stroke="white" strokeWidth="2.5" strokeLinecap="round" d="M15 29h15"/></>},
  globe: {color:"#0284c7",light:"#e0f2fe",content:<><circle cx="24" cy="24" r="18" fill="#38bdf8"/><path d="M7 24h34M11 15h26M11 33h26" stroke="#e0f2fe" strokeWidth="2"/><ellipse cx="24" cy="24" rx="8" ry="18" fill="none" stroke="white" strokeWidth="2"/><circle cx="24" cy="24" r="18" fill="none" stroke="#0284c7" strokeWidth="2"/></>},
  database: {color:"#4f46e5",light:"#e0e7ff",content:<><path d="M8 13v23c0 8 32 8 32 0V13" fill="#818cf8"/><path d="M8 25c0 8 32 8 32 0M8 35c0 8 32 8 32 0" stroke="#4338ca" strokeWidth="2" fill="none"/><ellipse cx="24" cy="13" rx="16" ry="7" fill="#c7d2fe" stroke="#6366f1" strokeWidth="2"/><path d="M14 21h3M14 31h3" stroke="white" strokeWidth="2" strokeLinecap="round"/></>},
  mail: {color:"#db2777",light:"#fce7f3",content:<><rect x="5" y="10" width="38" height="28" rx="5" fill="#f9a8d4"/><path d="m6 14 18 14 18-14" fill="none" stroke="#be185d" strokeWidth="2.5" strokeLinejoin="round"/><path d="m7 35 12-11m22 11L29 24" stroke="#ec4899" strokeWidth="2"/><circle cx="38" cy="36" r="7" fill="#db2777"/><path d="m35 36 2 2 4-5" stroke="white" strokeWidth="2" fill="none" strokeLinecap="round"/></>},
  shield: {color:"#059669",light:"#d1fae5",content:<><path d="m24 4 16 7v13c0 9-6 15-16 20C14 39 8 33 8 24V11z" fill="#34d399"/><path d="M24 4v40c10-5 16-11 16-20V11z" fill="#10b981"/><path d="m16 24 5 5 11-12" stroke="white" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" fill="none"/></>},
  terminal: {color:"#334155",light:"#e2e8f0",content:<><rect x="4" y="8" width="40" height="32" rx="6" fill="#334155"/><path d="M4 14h40" stroke="#64748b" strokeWidth="2"/><circle cx="9" cy="11" r="1.2" fill="#fda4af"/><circle cx="13" cy="11" r="1.2" fill="#fde68a"/><path d="m12 22 7 6-7 6m13 0h10" stroke="#6ee7b7" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" fill="none"/></>},
  server: {color:"#0f766e",light:"#ccfbf1",content:<>{[7,20,33].map(y=><g key={y}><rect x="6" y={y} width="36" height="10" rx="3" fill="#5eead4"/><circle cx="13" cy={y+5} r="2" fill="#0f766e"/><path d={`M22 ${y+5}h12`} stroke="#0d9488" strokeWidth="2" strokeLinecap="round"/></g>)}</>},
  user: {color:"#2563eb",light:"#dbeafe",content:<><circle cx="24" cy="15" r="9" fill="#60a5fa"/><path d="M7 40v-5c0-13 34-13 34 0v5z" fill="#3b82f6"/><path d="M17 32h14" stroke="#dbeafe" strokeWidth="2" strokeLinecap="round"/></>},
  package: {color:"#b45309",light:"#ffedd5",content:<><path d="m24 5 18 10v19L24 44 6 34V15z" fill="#fbbf24"/><path d="m24 25 18-10v19L24 44z" fill="#d97706"/><path d="m6 15 18 10 18-10M24 25v19M15 10l18 10" fill="none" stroke="#92400e" strokeWidth="2" strokeLinejoin="round"/></>},
  chart: {color:"#7c3aed",light:"#ede9fe",content:<><rect x="6" y="25" width="8" height="16" rx="2" fill="#c4b5fd"/><rect x="20" y="16" width="8" height="25" rx="2" fill="#a78bfa"/><rect x="34" y="7" width="8" height="34" rx="2" fill="#8b5cf6"/><path d="M5 42h39" stroke="#6d28d9" strokeWidth="2" strokeLinecap="round"/></>},
  code: {color:"#4f46e5",light:"#e0e7ff",content:<><rect x="4" y="8" width="40" height="32" rx="6" fill="#a5b4fc"/><path d="M4 15h40" stroke="#6366f1" strokeWidth="2"/><path d="m17 21-7 7 7 7m14-14 7 7-7 7m-4-15-6 16" stroke="#3730a3" strokeWidth="2.5" fill="none" strokeLinecap="round" strokeLinejoin="round"/></>},
  key: {color:"#ca8a04",light:"#fef9c3",content:<><circle cx="16" cy="17" r="11" fill="#facc15"/><circle cx="16" cy="17" r="4" fill="#fef9c3"/><path d="m23 24 18 18 5-5-4-4-4 3-4-4 3-3-9-9z" fill="#eab308" stroke="#a16207" strokeWidth="1.5"/></>},
};
const groups: Record<string,string[]> = {
  folder:["files","admin-files","ftp-accounts","backups"],globe:["domains","dns","ips"],database:["databases"],mail:["mail","notifications"],shield:["security","yakou-shield","ssl"],terminal:["terminal","yakou-terminal"],server:["server-status","settings","cache","updates"],user:["users","profile"],package:["packages","docker-apps","migrations"],chart:["disk-usage","logs"],code:["applications","php-settings","php-pools","python-apps","cron","automation"],key:["api-tokens","ssh-keys"],
};
export function YakouIllustration({ tool, fallback }: {tool:string;fallback:ReactNode}) {
  const kind=Object.keys(groups).find(k=>groups[k].includes(tool));
  if(!kind) return <span className="yk-art-fallback">{fallback}</span>;
  const item=art[kind];
  return <svg aria-hidden="true" focusable="false" viewBox="0 0 56 56" className="yk-art-svg"><rect x="1" y="1" width="54" height="54" rx="15" fill={item.light}/><g transform="translate(4 4)">{item.content}</g><circle cx="49" cy="7" r="3" fill={item.color} opacity=".28"/></svg>;
}
