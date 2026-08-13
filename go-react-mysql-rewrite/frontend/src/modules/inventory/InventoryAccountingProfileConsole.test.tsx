import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { InventoryAccountingProfileConsole } from "./InventoryAccountingProfileConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("loads and saves complete inventory accounting profile", async () => {
  const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/inventory/api/accounting-profile/"
    ? { code: 0, data: { profile: { inventory_account_id: 11, purchase_clearing_account_id: 12, cost_of_sales_account_id: 13, cost_variance_account_id: 14, is_active: true }, accounts: [{ id: 11, code: "1405", name: "库存商品" }, { id: 12, code: "2202", name: "采购暂估" }, { id: 13, code: "6401", name: "主营业务成本" }, { id: 14, code: "1406", name: "成本差异" }] } }
    : { code: 0, data: null } }));
  vi.stubGlobal("fetch", fetchMock);
  render(<InventoryAccountingProfileConsole />);
  expect(await screen.findByText("库存会计配置")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "保存配置" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/accounting-profile/", expect.objectContaining({ method: "POST" })));
});
