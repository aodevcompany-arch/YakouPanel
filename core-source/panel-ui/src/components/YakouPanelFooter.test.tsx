import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { YakouPanelFooter } from "./YakouPanelFooter";
vi.mock("../hooks/useBranding", () => ({ useBranding: () => ({ brandText: "yakouPanel" }) }));
describe("yakouPanel release footer", () => {
  it("offers corresponding source, license and release identity", () => {
    render(<YakouPanelFooter />);
    expect(screen.getByRole("link", { name: "Source code" })).toHaveAttribute("href", "/yakou-source.tar.gz");
    expect(screen.getByRole("link", { name: "Legal & licenses" })).toHaveAttribute("href", "/yakou-legal.html");
    expect(screen.getByText("V2.0 RC1 · UNIFIED NATIVE · CORE 1.5")).toBeInTheDocument();
  });
});
