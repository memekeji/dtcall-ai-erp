import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApprovalRequestsConsole } from "./ApprovalRequestsConsole";

describe("ApprovalRequestsConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists approval requests and submits a request through OA paths", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, title: "北京出差申请", content: "参加行业峰会", flow_id: 2, flow_name: "出差审批", status: "pending", submit_time: "2026-07-29 09:00:00", attachments: "[]" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 2, name: "出差审批", code: "TRAVEL_FLOW", is_active: true }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "审批申请已提交", data: { id: 5 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<ApprovalRequestsConsole />);
    expect(await screen.findByText("北京出差申请")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "发起审批" }));
	  await screen.findByRole("option", { name: /出差审批/ });
    fireEvent.change(screen.getByLabelText(/申请标题/), { target: { value: "上海培训申请" } });
	  fireEvent.change(screen.getByLabelText(/审批流程/), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));

    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(3, "/oa/approval/request/add/", expect.objectContaining({ method: "POST" }));
  });

  it("does not offer disabled approval flows when submitting a request", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [{ id: 2, name: "出差审批", code: "TRAVEL_FLOW", is_active: true }, { id: 3, name: "停用流程", code: "DISABLED_FLOW", is_active: false }] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<ApprovalRequestsConsole />);
    await screen.findByText("暂无审批申请");
    fireEvent.click(screen.getByRole("button", { name: "发起审批" }));
    expect(await screen.findByRole("option", { name: /出差审批/ })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /停用流程/ })).not.toBeInTheDocument();
  });
});
