import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InventoryBalancesConsole } from "./InventoryBalancesConsole";
import { InventoryTransactionsConsole } from "./InventoryTransactionsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("inventory ledger consoles", () => {
  it("shows inventory balance rows and summary", async () => {
    vi.stubGlobal("fetch", vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/inventory/api/" ? ({ code: 0, data: [{ id: 3, item_code: "AL-01", item_name: "铝板", item_unit: "张", category_name: "原材料", warehouse_name: "主仓", location_name: "A-01", batch_number: "B-01", quantity: 12, locked_quantity: 2, available_quantity: 10, unit_cost: 20, total_cost: 240, status: "normal", status_display: "正常", expiry_date: "" }], total: { total_quantity: 12, total_value: 240 } }) : ({ code: 0, data: [] }) })));
    render(<InventoryBalancesConsole />);
    expect(await screen.findByText("铝板")).toBeInTheDocument();
    expect(screen.getByText("库存数量 12")).toBeInTheDocument();
    expect(screen.getByText("库存价值 240.00")).toBeInTheDocument();
  });

  it("shows inventory transactions", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [{ id: 5, transaction_type: "stock_in", transaction_type_display: "入库", transaction_code: "IN-001", item_code: "AL-01", item_name: "铝板", warehouse_name: "主仓", location_name: "A-01", batch_number: "B-01", quantity: 12, unit_cost: 20, before_quantity: 0, after_quantity: 12, operator_name: "张三", create_time: "2026-07-29 10:00:00" }] }) }));
    render(<InventoryTransactionsConsole />);
    expect(await screen.findByText("IN-001")).toBeInTheDocument();
    expect(screen.getAllByText("入库").length).toBeGreaterThan(0);
  });
});
