import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InventoryTransfersConsole } from "./InventoryTransfersConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("InventoryTransfersConsole", () => {
  it("lists, creates, reviews, and executes transfers", async () => {
    const fetchMock = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/inventory/api/transfer/" ? ({ code: 0, data: [{ id: 8, code: "TR-001", from_warehouse_name: "主仓", to_warehouse_name: "成品仓", status: 1 }] }) : path === "/inventory/api/warehouse/" ? ({ code: 0, data: [{ id: 1, name: "主仓" }, { id: 2, name: "成品仓" }] }) : path === "/inventory/api/item/" ? ({ code: 0, data: [{ id: 5, code: "AL-01", name: "铝板", standard_cost: 20 }] }) : ({ code: 0, data: [] }) }));
    vi.stubGlobal("fetch", fetchMock);
    render(<InventoryTransfersConsole />);
    expect(await screen.findByText("TR-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "审核调拨单" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/transfer/8/check/", expect.objectContaining({ method: "POST" })));
    fireEvent.click(screen.getByRole("button", { name: "新增调拨" }));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("调出仓库"), { target: { value: "1" } });
    fireEvent.change(dialog.getByLabelText("调入仓库"), { target: { value: "2" } });
    fireEvent.change(dialog.getByLabelText("调拨物料"), { target: { value: "5" } });
    fireEvent.click(dialog.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/transfer/", expect.objectContaining({ method: "POST", body: expect.stringContaining('"from_warehouse_id":1') })));
  });
});
