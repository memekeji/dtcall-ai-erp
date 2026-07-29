import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApprovalPendingConsole } from "./ApprovalPendingConsole";

describe("ApprovalPendingConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads pending approvals, approves one, and refreshes its audit trail", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ approval_id: 12, task_id: 9, title: "北京出差申请", flow_name: "出差审批", step_name: "部门负责人", content: "参加行业峰会", status: "in_review" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 2, approval_id: 12, step_name: "部门负责人", action: "submit", comment: "提交申请", handler_id: 3, created_at: "2026-07-29 09:00:00" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "审批已通过", data: { status: "approved" } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 3, approval_id: 12, step_name: "部门负责人", action: "approve", comment: "同意出差", handler_id: 8, created_at: "2026-07-29 10:00:00" }] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<ApprovalPendingConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "处理北京出差申请" }));
    expect(await screen.findByText("提交申请")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("审批意见"), { target: { value: "同意出差" } });
    fireEvent.click(screen.getByRole("button", { name: "同意" }));

    expect(await screen.findByRole("status")).toHaveTextContent("审批已通过");
    expect(fetchMock).toHaveBeenNthCalledWith(3, "/approval/api/12/action/", expect.objectContaining({ method: "POST" }));
    expect(await screen.findByRole("cell", { name: "同意出差" })).toBeInTheDocument();
  });
});
