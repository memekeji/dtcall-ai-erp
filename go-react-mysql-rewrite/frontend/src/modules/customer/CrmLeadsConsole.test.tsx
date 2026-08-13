import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CrmLeadsConsole } from "./CrmLeadsConsole";

describe("CrmLeadsConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads leads and performs duplicate preview, assignment, invalidation and conversion", async () => {
    const fetchMock = vi.fn((path: string, init?: RequestInit) => {
      if (path.startsWith("/customer/crm/leads/duplicate-preview/")) return Promise.resolve({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 8, company_name: "上海同业", status: "new", status_label: "新建" }] }) });
      if (path === "/customer/crm/leads/actions/assign/" || path === "/customer/crm/leads/actions/invalidate/" || path === "/customer/crm/leads/4/convert/") return Promise.resolve({ ok: true, json: async () => ({ code: 0, message: "操作成功", summary: { success: 1, failed: 0 }, data: { customer_id: 21, contact_id: 22 } }) });
      if (init?.method === "POST") return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: { id: 12 }, message: "线索已创建" }) });
      return Promise.resolve({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, company_name: "杭州数科", contact_name: "王经理", phone: "13800000000", status: "qualified", status_label: "已确认", score: 80, owner_name: "销售一部", department_name: "华东销售" }] }) });
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("confirm", vi.fn(() => true));
    render(<CrmLeadsConsole />);

    expect(await screen.findByText("杭州数科")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "重复预览" }));
    expect(await screen.findByText("上海同业")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "分配" }));
    fireEvent.change(screen.getByLabelText("负责人 ID"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("部门 ID"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "确认分配" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/customer/crm/leads/actions/assign/", expect.objectContaining({ method: "POST" })));
    fireEvent.click(screen.getByRole("button", { name: "作废" }));
    fireEvent.change(screen.getByLabelText("作废原因"), { target: { value: "无采购计划" } });
    fireEvent.click(screen.getByRole("button", { name: "确认作废" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/customer/crm/leads/actions/invalidate/", expect.objectContaining({ method: "POST" })));
    fireEvent.click(screen.getByRole("button", { name: "转化为客户" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/customer/crm/leads/4/convert/", expect.objectContaining({ method: "POST" })));
  });

  it("creates a lead with identity validation controls", async () => {
    vi.stubGlobal("fetch", vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/customer/crm/leads/" ? { code: 0, message: "线索已创建", data: { id: 12 } } : { code: 0, count: 0, data: [] } })));
    render(<CrmLeadsConsole />);
    await screen.findByText("暂无线索");
    fireEvent.click(screen.getByRole("button", { name: "新增线索" }));
    fireEvent.change(screen.getByLabelText("企业名称"), { target: { value: "上海智造" } });
    fireEvent.change(screen.getByLabelText("线索评分"), { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "保存线索" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("线索已创建"));
  });
});
