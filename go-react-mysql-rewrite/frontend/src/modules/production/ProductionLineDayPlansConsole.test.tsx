import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProductionLineDayPlansConsole } from "./ProductionLineDayPlansConsole";

describe("ProductionLineDayPlansConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists, saves, changes status, and deletes line day plans", async () => {
    const item = { id: 4, code: "DPL-001", name: "车架日计划", production_line: "一号生产线", plan_date: "2026-07-30", production_plan_id: 2, production_plan_name: "七月交付计划", quantity: "120.00", completed_quantity: "40.00", completion_rate: 33.33, status: 1, status_display: "待审核", manager_id: 9, manager_name: "张三", description: "车架装配日计划" };
    const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("datalist") ? { code: 0, count: 1, data: [item] } : { code: 0, msg: "操作成功", data: { id: 5 } } }));
    vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("confirm", vi.fn(() => true));
    render(<ProductionLineDayPlansConsole />);

    expect(await screen.findByText("DPL-001")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新建日计划" }));
    fireEvent.change(screen.getByLabelText("日计划名称"), { target: { value: "喷涂日计划" } });
    fireEvent.change(screen.getByLabelText("日计划编号"), { target: { value: "DPL-002" } });
    fireEvent.change(screen.getByLabelText("生产线"), { target: { value: "二号生产线" } });
    fireEvent.change(screen.getByLabelText("计划日期"), { target: { value: "2026-07-31" } });
    fireEvent.change(screen.getByLabelText("关联生产计划 ID"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("计划数量"), { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/line/dayplan/add/", expect.objectContaining({ method: "POST" })));

    fireEvent.click(await screen.findByRole("button", { name: "审核日计划" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/line/dayplan/review/4/", expect.objectContaining({ method: "POST" })));
    fireEvent.click(screen.getByRole("button", { name: "编辑日计划" }));
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/line/dayplan/edit/4/", expect.objectContaining({ method: "POST" })));
    fireEvent.click(screen.getByRole("button", { name: "删除日计划" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/line/dayplan/delete/4/", expect.objectContaining({ method: "POST" })));
  });

  it("shows start and complete actions for reviewed and running plans", async () => {
    const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("datalist") ? { code: 0, data: [{ id: 4, code: "DPL-001", name: "车架日计划", quantity: "120", completed_quantity: "0", completion_rate: 0, status: 2, status_display: "已审核" }] } : { code: 0 } }));
    vi.stubGlobal("fetch", fetchMock); render(<ProductionLineDayPlansConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "启动日计划" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/line/dayplan/start/4/", expect.objectContaining({ method: "POST" })));
  });
});
