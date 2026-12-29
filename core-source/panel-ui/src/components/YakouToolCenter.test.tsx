import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { YakouToolCenter } from "./YakouToolCenter";
import type { NavItem } from "../nav";
const nav: NavItem[] = [
  { key: "files", label: "File Manager", path: "/yakou-panel/files", icon: null },
  { key: "databases", label: "Databases", path: "/yakou-panel/databases", icon: null },
];
describe("yakouPanel tool center", () => {
  it("uses only supplied capability-filtered tools and real routes", () => {
    render(<MemoryRouter><YakouToolCenter nav={nav} admin={false} /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "File Manager" })).toHaveAttribute("href", "/yakou-panel/files");
    expect(screen.queryByRole("link", { name: /create a new account/i })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "databases" } });
    expect(screen.queryByRole("link", { name: "File Manager" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Databases" })).toBeInTheDocument();
  });
  it("collapses categories and opens matching tools during search", () => {
    render(<MemoryRouter><YakouToolCenter nav={nav} admin={false} /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: /collapse all/i }));
    expect(screen.queryByRole("link", { name: "File Manager" })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "files" } });
    expect(screen.getByRole("link", { name: "File Manager" })).toBeInTheDocument();
  });
  it("links admin creation to the real account drawer", () => {
    render(<MemoryRouter><YakouToolCenter nav={[]} admin /></MemoryRouter>);
    expect(screen.getByRole("link", { name: /create a new account/i })).toHaveAttribute("href", "/yakou-admin/users?yakou_create=1");
  });
});
