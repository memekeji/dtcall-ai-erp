import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InventoryStockOutsConsole } from "./InventoryStockOutsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("InventoryStockOutsConsole", () => {
  it("lists stock-out orders and runs review and outbound actions", async () => {
    const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/inventory/api/stockout/" ? ({ code: 0, data: [{ id: 8, code: "OUT-001", stock_out_type_display: "销售出库", warehouse_name: "主仓", total_quantity: 3, total_amount: 60, status: 1, status_display: "待审核" }] }) : ({ code: 0, data: [] }) }));
    vi.stubGlobal("fetch", fetchMock);
    render(<InventoryStockOutsConsole />);
    expect(await screen.findByText("OUT-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "审核出库单" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/stockout/8/check/", expect.objectContaining({ method: "POST" })));
  });

  it("creates a stock-out order with its line items", async () => {
    const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/inventory/api/item/" ? ({ code: 0, data: [{ id: 5, code: "AL-01", name: "铝板", standard_cost: 20 }] }) : path === "/inventory/api/warehouse/" ? ({ code: 0, data: [{ id: 2, name: "主仓" }] }) : ({ code: 0, data: [] }) }));
    vi.stubGlobal("fetch", fetchMock);
    render(<InventoryStockOutsConsole />);
    await screen.findByText("暂无出库单");
    fireEvent.click(screen.getByRole("button", { name: "新增出库" }));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("出库仓库"), { target: { value: "2" } });
    fireEvent.click(dialog.getByRole("button", { name: "添加物料" }));
    fireEvent.change(dialog.getByLabelText("出库数量"), { target: { value: "3" } });
    fireEvent.click(dialog.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/stockout/", expect.objectContaining({ method: "POST", body: expect.stringContaining('"item_id":5') })));
  });
});
