import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { InventoryCostAdjustmentsConsole } from "./InventoryCostAdjustmentsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists cost adjustments and submits approval", async () => {
  const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/inventory/api/cost-adjustment/"
    ? { code: 0, data: [{ id: 8, code: "COST-001", item_name: "铝板", warehouse_name: "主仓", before_unit_cost: 20, new_unit_cost: 22, quantity: 5, adjustment_amount: 10, status: "pending", status_display: "待审批" }] }
    : { code: 0, data: null } }));
  vi.stubGlobal("fetch", fetchMock);
  render(<InventoryCostAdjustmentsConsole />);
  expect(await screen.findByText("COST-001")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "审批成本调整" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/cost-adjustment/8/approve/", expect.objectContaining({ method: "POST" })));
});
