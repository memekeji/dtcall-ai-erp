import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FinanceConsole } from "./FinanceConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("FinanceConsole", () => {
  it("loads invoices and creates a receipt through legacy finance routes", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const path = String(input);
      if (path.includes("/income/add/")) return { ok: true, json: async () => ({ code: 0, msg: "添加成功" }) };
      if (path.includes("/income/datalist/")) return { ok: true, json: async () => ({ code: 0, data: [{ id: 8, invoice_id: 1, amount: "1200.00", income_date: "2026-08-12", remark: "首付款" }] }) };
      return { ok: true, json: async () => ({ code: 0, data: [{ id: 1, code: "FP-001", amount: "5000.00", enter_amount: "1200.00", invoice_title: "北京客户", invoice_type: 1 }] }) };
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<FinanceConsole />);
    expect(await screen.findByText("FP-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "回款" }));
    fireEvent.click(screen.getByRole("button", { name: "新增回款" }));
    fireEvent.change(screen.getByLabelText("关联发票"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("回款金额"), { target: { value: "1200" } });
    fireEvent.change(screen.getByLabelText("回款日期"), { target: { value: "2026-08-12" } });
    fireEvent.click(screen.getByRole("button", { name: "保存回款" }));

    expect(await screen.findByRole("status")).toHaveTextContent("添加成功");
    expect(fetchMock).toHaveBeenCalledWith("/finance/income/add/", expect.objectContaining({ method: "POST" }));
  });
});
