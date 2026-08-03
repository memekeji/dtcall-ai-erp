import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ContractsConsole } from "./ContractsConsole";

describe("ContractsConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists sales contracts and creates a new contract through legacy routes", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, code: "HT-2026-001", name: "北京年度服务合同", customer: "北京客户", category_id: 2, types: 1, cost: "128000.00", sign_time: "2026-07-01", start_time: "2026-07-01", end_time: "2027-06-30", is_tax: false, tax: "0.00", remark: "", check_status: 0, create_time: "2026-07-01 09:00:00" }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "添加成功", data: { id: 8 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 2, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<ContractsConsole />);
    expect(await screen.findByText("北京年度服务合同")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增合同" }));
    fireEvent.change(screen.getByLabelText("合同编号"), { target: { value: "HT-2026-002" } });
    fireEvent.change(screen.getByLabelText("合同名称"), { target: { value: "上海维护合同" } });
    fireEvent.change(screen.getByLabelText("客户ID"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("客户名称"), { target: { value: "上海客户" } });
    fireEvent.change(screen.getByLabelText("合同分类ID"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("合同金额"), { target: { value: "99000.50" } });
    fireEvent.click(screen.getByRole("button", { name: "保存合同" }));

    expect(await screen.findByRole("status")).toHaveTextContent("添加成功");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/contract/sales/add/", expect.objectContaining({ method: "POST" }));
  });


	 it("archives an active contract through the legacy lifecycle route", async () => {
		 const fetchMock = vi.fn()
			 .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, code: "HT-2026-001", name: "北京年度服务合同", customer: "北京客户", category_id: 2, types: 1, cost: "128000.00", sign_time: "2026-07-01", start_time: "2026-07-01", end_time: "2027-06-30", is_tax: false, tax: "0.00", remark: "", check_status: 2, archive_time: 0, stop_time: 0, void_time: 0, create_time: "2026-07-01 09:00:00" }] }) })
			 .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "归档成功" }) })
			 .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [] }) });
		 vi.stubGlobal("fetch", fetchMock);
		 vi.spyOn(window, "confirm").mockReturnValue(true);
		 render(<ContractsConsole />);
		 expect(await screen.findByText("北京年度服务合同")).toBeInTheDocument();
		 fireEvent.click(screen.getByRole("button", { name: "归档合同" }));
		 expect(await screen.findByRole("status")).toHaveTextContent("归档成功");
		 expect(fetchMock).toHaveBeenNthCalledWith(2, "/contract/archive/action/", expect.objectContaining({ method: "POST", body: JSON.stringify({ id: 4 }) }));
	 });
});
