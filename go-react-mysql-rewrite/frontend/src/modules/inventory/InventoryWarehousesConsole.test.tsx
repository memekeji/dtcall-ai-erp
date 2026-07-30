import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InventoryWarehousesConsole } from "./InventoryWarehousesConsole";

describe("InventoryWarehousesConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads warehouses and writes JSON create and update requests", async () => {
    const item = { id: 7, name: "上海主仓", code: "SH-MAIN", warehouse_type: "主仓库", address: "上海", manager: "张三", capacity: 1000, used_capacity: 250, usage_rate: 25, status: 1, status_display: "启用", is_default: true, remark: "" };
    const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => ({ ok: true, json: async () => path === "/inventory/api/warehouse/" ? { code: 0, data: [item] } : { code: 0, msg: "创建成功", data: { id: 8 } } }));
    vi.stubGlobal("fetch", fetchMock);
    render(<InventoryWarehousesConsole />);

    expect(await screen.findByText(/上海主仓/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增仓库" }));
    fireEvent.change(screen.getByLabelText(/仓库名称/), { target: { value: "苏州分仓" } });
    fireEvent.change(screen.getByLabelText(/仓库编码/), { target: { value: "SZ-BRANCH" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/warehouse/", expect.objectContaining({ method: "POST" })));
    const [, request] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(JSON.parse(String(request.body))).toEqual(expect.objectContaining({ name: "苏州分仓", code: "SZ-BRANCH", warehouse_type: "main" }));

    expect(await screen.findByText(/上海主仓/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "编辑仓库" }));
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/warehouse/7/", expect.objectContaining({ method: "PUT" })));
  });
});
