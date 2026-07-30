import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApprovalTypesConsole } from "./ApprovalTypesConsole";

describe("ApprovalTypesConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it("lists approval types and saves a new type through legacy paths", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, name: "采购申请", code: "APPROVAL_001", description: "采购物料", icon: "layui-icon-cart", sort_order: 1, is_active: true, created_at: "2026-07-29 09:00:00" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "审批类型保存成功！", data: { id: 5 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<ApprovalTypesConsole />);
    expect(await screen.findByText("采购申请")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "添加审批类型" }));
    fireEvent.change(screen.getByLabelText(/类型名称/), { target: { value: "报销申请" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/approval/approval_type/add/", expect.objectContaining({ method: "POST" }));
  });
});
