import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CustomersConsole } from "./CustomersConsole";

describe("CustomersConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists customers and creates a customer through Django-compatible paths", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, name: "杭州数科", source_id: 3, source_name: "展会", grade_id: 2, grade_name: "A类", industry_id: 0, services_id: 4, intent_name: "高意向", province: "浙江", city: "杭州", district: "西湖", town: "", address: "西溪路", content: "数据服务", market: "软件", remark: "重点客户", tax_bank: "", tax_banksn: "", tax_num: "", tax_mobile: "", tax_address: "", created_at: "2026-07-29 09:00:00" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "客户添加成功！", data: { id: 5 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<CustomersConsole />);
    expect(await screen.findByText("杭州数科")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增客户" }));
    fireEvent.change(screen.getByLabelText(/客户名称/), { target: { value: "上海智造" } });
    fireEvent.click(screen.getByRole("button", { name: "保存客户" }));

    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/customer/create/", expect.objectContaining({ method: "POST" }));
  });
});
