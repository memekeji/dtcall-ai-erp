import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InventoryPurchasesConsole } from "./InventoryPurchasesConsole";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("InventoryPurchasesConsole", () => {
  it("lists purchase orders and sends their review and receive actions", async () => {
    let reviewed = false;
    const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => {
      if (path === "/inventory/api/purchase/8/review/") { reviewed = true; return { code: 0, data: null }; }
      if (path === "/inventory/api/purchase/") return { code: 0, data: [{ id: 8, code: "PO-001", supplier_name: "华东物资", status: reviewed ? 2 : 1 }] };
      return { code: 0, data: [] };
    }}));
    vi.stubGlobal("fetch", fetchMock);

    render(<InventoryPurchasesConsole />);
    expect(await screen.findByText("PO-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "审核采购单" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/purchase/8/review/", expect.objectContaining({ method: "POST" })));

    fireEvent.click(await screen.findByRole("button", { name: "确认收货" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/purchase/8/receive/", expect.objectContaining({ method: "POST" })));
  });

  it("loads references and creates a purchase order with quantity and price", async () => {
    const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => {
      if (path === "/inventory/api/purchase/") return { code: 0, data: [] };
      if (path.startsWith("/contract/supplier/datalist/")) return { code: 0, data: [{ id: 2, name: "华东物资" }] };
      if (path === "/inventory/api/warehouse/") return { code: 0, data: [{ id: 1, name: "主仓" }] };
      if (path === "/inventory/api/item/") return { code: 0, data: [{ id: 5, code: "AL-01", name: "铝板", standard_cost: 20 }] };
      return { code: 0, data: [] };
    }}));
    vi.stubGlobal("fetch", fetchMock);

    render(<InventoryPurchasesConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "新建订单" }));
    const dialog = within(await screen.findByRole("dialog", { name: "新建采购订单" }));
    fireEvent.change(dialog.getByLabelText("供应商"), { target: { value: "2" } });
    fireEvent.change(dialog.getByLabelText("收货仓库"), { target: { value: "1" } });
    fireEvent.change(dialog.getByLabelText("采购物料"), { target: { value: "5" } });
    fireEvent.change(dialog.getByLabelText("采购数量"), { target: { value: "3" } });
    fireEvent.change(dialog.getByLabelText("采购单价"), { target: { value: "18.5" } });
    fireEvent.click(dialog.getByRole("button", { name: "保存" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/purchase/", expect.objectContaining({ method: "POST", body: JSON.stringify({ supplier_id: 2, warehouse_id: 1, items: [{ item_id: 5, quantity: 3, unit_price: 18.5 }] }) })));
  });
});
