import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProductionDataConsole } from "./ProductionDataConsole";

const api = vi.fn();
vi.mock("../../shared/api/client", () => ({ api: (...args: unknown[]) => api(...args) }));

describe("ProductionDataConsole", () => {
  afterEach(() => api.mockReset());
  it("复制 SOP", async () => {
    api.mockResolvedValueOnce({ code: 0, data: [] }).mockResolvedValueOnce({ code: 0, data: [{ id: 3, code: "SOP-001", name: "装配 SOP", procedure_id: 2, version: "1.0", content: "装配说明", status: true }] }).mockResolvedValueOnce({ code: 0 }).mockResolvedValueOnce({ code: 0, data: [{ id: 3, code: "SOP-001", name: "装配 SOP", procedure_id: 2, version: "1.0", content: "装配说明", status: true }] });
    render(<ProductionDataConsole />);
    expect(await screen.findByText("SOP-001")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "复制 SOP" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/production/api/sop/3/copy/", { method: "POST" }));
  });
});
