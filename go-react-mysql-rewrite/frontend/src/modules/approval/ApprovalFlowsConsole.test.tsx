import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApprovalFlowsConsole } from "./ApprovalFlowsConsole";

describe("ApprovalFlowsConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists approval flows and saves a flow through legacy paths", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, name: "采购审批", code: "PURCHASE_FLOW_001", description: "采购申请", approval_type_id: 2, approval_type_name: "采购申请", is_active: true, created_at: "2026-07-29 09:00:00" }] }) })
	  .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 2, name: "采购申请" }] }) })
	  .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "审批流程保存成功！", data: { id: 5 } }) })
	  .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<ApprovalFlowsConsole />);
    expect(await screen.findByText("采购审批")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "添加审批流程" }));
    fireEvent.change(screen.getByLabelText(/流程名称/), { target: { value: "报销审批" } });
    fireEvent.change(screen.getByLabelText(/流程代码/), { target: { value: "REIMBURSE_FLOW_001" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    await screen.findByRole("status");
	  expect(fetchMock).toHaveBeenNthCalledWith(3, "/approval/approvalflow/add/", expect.objectContaining({ method: "POST" }));
  });
});
