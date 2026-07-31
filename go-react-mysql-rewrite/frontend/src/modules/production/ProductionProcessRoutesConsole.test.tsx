import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProductionProcessRoutesConsole } from "./ProductionProcessRoutesConsole";

const api = vi.fn();
vi.mock("../../shared/api/client", () => ({ api: (...args: unknown[]) => api(...args) }));

describe("ProductionProcessRoutesConsole", () => {
  afterEach(() => api.mockReset());
  it("审核待审核工艺路线", async () => {
    api.mockResolvedValueOnce({ code: 0, data: [{ id: 8, name: "装配路线", code: "PR-001", status: 1, version: "1.0", items: [] }] }).mockResolvedValueOnce({ code: 0 }).mockResolvedValueOnce({ code: 0, data: [] });
    render(<ProductionProcessRoutesConsole />);
    expect(await screen.findByText("PR-001")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "审核路线" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/production/api/process-route/8/audit/", { method: "POST" }));
  });
});
