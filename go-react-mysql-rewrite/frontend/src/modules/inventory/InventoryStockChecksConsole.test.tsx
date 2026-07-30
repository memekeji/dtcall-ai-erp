import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InventoryStockChecksConsole } from "./InventoryStockChecksConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
describe("InventoryStockChecksConsole", () => {
  it("lists, creates, and completes a stock check", async () => {
    const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/inventory/api/check/" ? ({ code: 0, data: [{ id: 8, code: "CK-001", warehouse_name: "主仓", status: 1 }] }) : path === "/inventory/api/warehouse/" ? ({ code: 0, data: [{ id: 1, name: "主仓" }] }) : path === "/inventory/api/item/" ? ({ code: 0, data: [{ id: 5, code: "AL-01", name: "铝板", standard_cost: 20 }] }) : ({ code: 0, data: [] }) }));
    vi.stubGlobal("fetch", fetchMock); render(<InventoryStockChecksConsole />);
    expect(await screen.findByText("CK-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "完成盘点" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/check/8/complete/", expect.objectContaining({ method: "POST" })));
    fireEvent.click(screen.getByRole("button", { name: "新增盘点" }));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("盘点仓库"), { target: { value: "1" } });
    fireEvent.change(dialog.getByLabelText("盘点物料"), { target: { value: "5" } });
    fireEvent.change(dialog.getByLabelText("实盘数量"), { target: { value: "3" } });
    fireEvent.click(dialog.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/check/", expect.objectContaining({ method: "POST", body: expect.stringContaining('"actual_quantity":3') })));
  });
});
