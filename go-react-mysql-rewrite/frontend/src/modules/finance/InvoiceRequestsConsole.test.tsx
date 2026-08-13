import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InvoiceRequestsConsole } from "./InvoiceRequestsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("InvoiceRequestsConsole", () => {
  it("loads, creates and approves invoice requests through legacy routes", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path.includes("/approval/")) return { ok: true, json: async () => ({ code: 0, msg: "审批成功" }) };
      if (path.includes("/add/")) return { ok: true, json: async () => ({ code: 0, msg: "申请成功" }) };
      return { ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, order_id: 7, order_number: "ORD-2026-01", customer_name: "华东客户", amount: "1200.00", invoice_type: 2, invoice_type_display: "普通发票", invoice_title: "华东客户", reason: "阶段验收", status: "pending", status_display: "待审核", applicant: "张三" }] }) };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<InvoiceRequestsConsole />);
    expect(await screen.findByText("ORD-2026-01")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新建开票申请" }));
    fireEvent.change(screen.getByLabelText("关联订单ID"), { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText("开票金额"), { target: { value: "1200" } });
    fireEvent.change(screen.getByLabelText("开票抬头"), { target: { value: "华东客户" } });
    fireEvent.change(screen.getByLabelText("申请理由"), { target: { value: "阶段验收" } });
    fireEvent.click(screen.getByRole("button", { name: "提交申请" }));
    expect(await screen.findByRole("status")).toHaveTextContent("申请成功");
    expect(fetchMock).toHaveBeenCalledWith("/finance/invoice-request/add/", expect.objectContaining({ method: "POST" }));

    fireEvent.click(screen.getByRole("button", { name: "批准申请" }));
    expect(await screen.findByRole("status")).toHaveTextContent("审批成功");
    expect(fetchMock).toHaveBeenCalledWith("/finance/invoice-request/approval/", expect.objectContaining({ method: "POST" }));
  });
});
