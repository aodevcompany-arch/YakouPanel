import type { ReactNode } from "react";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, vi } from "vitest";
import { YakouClientTerminal } from "./YakouClientTerminal";
import { YakouClientShield } from "./YakouClientShield";
import { getMySSHForwarding, getSSHConnection } from "../../apiClient";
vi.mock("../../apiClient", () => ({getMySSHForwarding:vi.fn(),getSSHConnection:vi.fn()}));
vi.mock("../../hooks/useQueries", () => ({useListQuery: () => ({items:[],total:0,isError:false,isLoading:false,isFetching:false,refetch:vi.fn()})}));
vi.mock("../../hooks/useServerCapabilities", () => ({useServerCapabilities: () => ({data:{security_enabled:false}})}));
const mount = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({defaultOptions:{queries:{retry:false}}})}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const conn = {host:"test.example",port:22,username:"testuser",command:"ssh testuser@test.example"};
describe("tenant security workspace", () => {
  it("does not expose an SSH command without the plan grant", async () => {
    vi.mocked(getMySSHForwarding).mockResolvedValue({ssh_enabled:false,ssh_forwarding_enabled:false});
    vi.mocked(getSSHConnection).mockResolvedValue(conn);
    mount(<YakouClientTerminal />);
    await screen.findByText("Shell access not granted by your plan");
    expect(screen.queryByText(conn.command)).not.toBeInTheDocument();
  });
  it("displays the tenant connection command only when granted", async () => {
    vi.mocked(getMySSHForwarding).mockResolvedValue({ssh_enabled:true,ssh_forwarding_enabled:false});
    vi.mocked(getSSHConnection).mockResolvedValue(conn);
    mount(<YakouClientTerminal />);
    expect(await screen.findByText(conn.command)).toBeInTheDocument();
  });
  it("links only to tenant routes", () => {
    mount(<YakouClientShield />);
    expect(screen.getByText("Server security module is disabled.")).toBeInTheDocument();
    const links=screen.getAllByRole("link");
    expect(links.length).toBeGreaterThan(0);
    for(const link of links) expect(link.getAttribute("href")).toMatch(/^\/yakou-panel\//);
  });
});
