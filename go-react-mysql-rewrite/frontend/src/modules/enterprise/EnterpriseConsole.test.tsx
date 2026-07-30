import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { EnterpriseConsole } from "./EnterpriseConsole";

describe("EnterpriseConsole", () => {
  it("loads legacy enterprise records and posts the complete create form", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [{ id: 7, title: "示例企业", city: "上海", bank: "中国银行", tax_num: "91310000", status: 1 }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "保存成功" }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<EnterpriseConsole />);

    expect(await screen.findByText("示例企业")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增企业" }));
    fireEvent.change(screen.getByLabelText(/企业名称/), { target: { value: "新企业" } });
    fireEvent.change(screen.getByLabelText("所在城市"), { target: { value: "杭州" } });
    fireEvent.change(screen.getByLabelText("开户银行"), { target: { value: "工商银行" } });
    fireEvent.change(screen.getByLabelText("银行账号"), { target: { value: "6222" } });
    fireEvent.change(screen.getByLabelText("纳税人识别号"), { target: { value: "91330000" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));

    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/enterprise/enterprise_add/", expect.objectContaining({ method: "POST" }));
    const secondRequest = fetchMock.mock.calls[1][1] as RequestInit;
    expect(secondRequest.body).toBeInstanceOf(URLSearchParams);
    expect((secondRequest.body as URLSearchParams).get("bank_sn")).toBe("6222");
    expect((secondRequest.body as URLSearchParams).get("tax_num")).toBe("91330000");
  });
});
