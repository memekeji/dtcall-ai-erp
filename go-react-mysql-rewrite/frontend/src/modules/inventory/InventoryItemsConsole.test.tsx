import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InventoryItemsConsole } from "./InventoryItemsConsole";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
describe("InventoryItemsConsole", () => {
  it("shows standard heading", async () => { vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [] }) })); render(<InventoryItemsConsole />); expect(await screen.findByRole("heading", { name: "物料管理" })).toBeInTheDocument(); });
  it("shows load error", async () => { vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, json: async () => ({ msg: "加载失败" }) })); render(<InventoryItemsConsole />); expect(await screen.findByRole("alert")).toHaveTextContent("加载失败"); });
  it("creates an item through the inventory API", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<InventoryItemsConsole />);
    await screen.findByText("暂无物料");
    fireEvent.click(screen.getByRole("button", { name: "新增物料" }));
    fireEvent.change(screen.getByLabelText("物料名称"), { target: { value: "螺丝" } });
    fireEvent.change(screen.getByLabelText("物料编码"), { target: { value: "SC-001" } });
    fireEvent.change(screen.getByLabelText("计量单位"), { target: { value: "个" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/item/", expect.objectContaining({ method: "POST", body: JSON.stringify({ name: "螺丝", code: "SC-001", unit: "个", category_id: 0, standard_cost: 0, status: 1 }) })));
  });
  it("updates an item through the inventory API", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [{ id: 7, name: "旧物料", code: "OLD-7", category_name: "五金", unit: "个" }] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<InventoryItemsConsole />);
    await screen.findByText("旧物料");
    fireEvent.click(screen.getByRole("button", { name: "编辑物料" }));
    fireEvent.change(screen.getByLabelText("物料名称"), { target: { value: "新物料" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/item/7/", expect.objectContaining({ method: "PUT", body: JSON.stringify({ name: "新物料", code: "OLD-7", unit: "个", category_id: 0, standard_cost: 0, status: 1 }) })));
  });
  it("deletes a confirmed item through the inventory API", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [{ id: 7, name: "旧物料", code: "OLD-7", category_name: "五金", unit: "个" }] }) });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("confirm", vi.fn(() => true));
    render(<InventoryItemsConsole />);
    await screen.findByText("旧物料");
    fireEvent.click(screen.getByRole("button", { name: "删除物料" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/item/7/", expect.objectContaining({ method: "DELETE" })));
  });
});
