import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InventoryStockInsConsole } from "./InventoryStockInsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("InventoryStockInsConsole", () => {
  it("lists stock-in orders and runs review and stocking actions", async () => {
    const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/inventory/api/stockin/" ? ({ code: 0, data: [{ id: 8, code: "IN-001", stock_in_type: "purchase", stock_in_type_display: "采购入库", warehouse_name: "主仓", supplier_name: "供应商", total_quantity: 3, total_amount: 60, status: 1, status_display: "待审核", create_time: "2026-07-29 10:00:00" }] }) : ({ code: 0, data: [] }) }));
    vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("confirm", vi.fn(() => true));
    render(<InventoryStockInsConsole />);
    expect(await screen.findByText("IN-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "审核入库单" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/stockin/8/check/", expect.objectContaining({ method: "POST" })));
  });

  it("creates a stock-in order with its line items", async () => {
    const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/inventory/api/item/" ? ({ code: 0, data: [{ id: 5, code: "AL-01", name: "铝板", standard_cost: 20 }] }) : path === "/inventory/api/warehouse/" ? ({ code: 0, data: [{ id: 2, name: "主仓" }] }) : ({ code: 0, data: [] }) }));
    vi.stubGlobal("fetch", fetchMock);
    render(<InventoryStockInsConsole />);
    await screen.findByText("暂无入库单");
    fireEvent.click(screen.getByRole("button", { name: "新增入库" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("入库仓库"), { target: { value: "2" } });
    fireEvent.click(dialog.getByRole("button", { name: "添加物料" }));
    fireEvent.change(dialog.getByLabelText("入库数量"), { target: { value: "3" } });
    fireEvent.click(dialog.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/stockin/", expect.objectContaining({ method: "POST", body: expect.stringContaining('"item_id":5') })));
  });
});
