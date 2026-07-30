import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InventoryCategoriesConsole } from "./InventoryCategoriesConsole";

describe("InventoryCategoriesConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads legacy categories and sends JSON for create and update", async () => {
    const item = { id: 7, name: "金属材料", code: "MAT", category_type: "原材料", parent_id: 0, parent_name: "", description: "", status: 1, status_display: "启用", sort: 10 };
    const fetchMock = vi.fn(async (path: string, _init?: RequestInit) => ({ ok: true, json: async () => path === "/inventory/api/category/" ? { code: 0, data: [item] } : { code: 0, msg: "创建成功", data: { id: 8 } } }));
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("confirm", vi.fn(() => true));
    render(<InventoryCategoriesConsole />);

    expect(await screen.findByText("金属材料")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增类别" }));
    fireEvent.change(screen.getByLabelText(/类别名称/), { target: { value: "铝板" } });
    fireEvent.change(screen.getByLabelText(/类别编码/), { target: { value: "MAT-AL" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/category/", expect.objectContaining({ method: "POST" })));
    const [, createRequest] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(createRequest.headers).toEqual(expect.objectContaining({ "Content-Type": "application/json" }));
    expect(JSON.parse(String(createRequest.body))).toEqual(expect.objectContaining({ name: "铝板", code: "MAT-AL", category_type: "material" }));

    expect(await screen.findByText("金属材料")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "编辑类别" }));
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/inventory/api/category/7/", expect.objectContaining({ method: "PUT" })));
  });
});
