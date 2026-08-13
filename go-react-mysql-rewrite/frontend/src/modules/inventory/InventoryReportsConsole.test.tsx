import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { InventoryReportsConsole } from "./InventoryReportsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("loads inventory summary, transaction, and valuation reports", async () => {
  const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path.startsWith("/inventory/api/report/summary/")
    ? { code: 0, data: { total_items: 2, total_quantity: 15, total_value: 300, by_category: [{ name: "原料", quantity: 15, value: 300 }], by_warehouse: [{ name: "主仓", quantity: 15, value: 300 }] } }
    : path.startsWith("/inventory/api/report/valuation/")
      ? { code: 0, data: { total_value: 288, batches: [{ inventory_id: 2, item_code: "AL-001", item_name: "铝板", warehouse_name: "主仓", location_name: "A-01", batch_number: "B-001", quantity: 12, locked_quantity: 0, available_quantity: 12, unit_cost: 24, total_cost: 288, expiry_date: "" }] } }
      : { code: 0, data: { total_in: 20, total_out: 5, transactions: [{ id: 1, transaction_type_display: "入库", transaction_code: "IN-001", item_name: "铝板", warehouse_name: "主仓", quantity: 20, create_time: "2026-08-12" }] } } }));
  vi.stubGlobal("fetch", fetchMock);
  render(<InventoryReportsConsole />);
  expect(await screen.findByText("库存汇总报表")).toBeInTheDocument();
  expect(await screen.findByText("原料")).toBeInTheDocument();
  expect(await screen.findByText("流水报表")).toBeInTheDocument();
  expect(await screen.findByText("库存估值报表")).toBeInTheDocument();
  expect(await screen.findByText("批次 B-001")).toBeInTheDocument();
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/report/transaction/", expect.anything()));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/report/valuation/", expect.anything()));
});
