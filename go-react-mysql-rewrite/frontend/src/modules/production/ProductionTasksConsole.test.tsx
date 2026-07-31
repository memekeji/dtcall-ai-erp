import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProductionTasksConsole } from "./ProductionTasksConsole";

describe("ProductionTasksConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists production tasks and performs save plus status transitions", async () => {
    const item = { id: 4, name: "车架焊接", code: "TASK-202607-001", plan_id: 2, plan_name: "七月交付计划", procedure_id: 7, procedure_name: "焊接", equipment_id: 3, equipment_name: "一号焊接机", assignee_id: 9, assignee_name: "张三", quantity: "120.00", completed_quantity: "40.00", status: 1, status_display: "待开始", completion_rate: 33.33, plan_start_time: "2026-07-29T08:00", plan_end_time: "2026-07-29T18:00", description: "焊接车架总成" };
    const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("datalist") ? { code: 0, count: 1, data: [item] } : { code: 0, msg: "操作成功", data: { id: 5 } } }));
    vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("confirm", vi.fn(() => true));
    render(<ProductionTasksConsole />);

    expect(await screen.findByText("车架焊接")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新建工单" }));
    fireEvent.change(screen.getByLabelText(/任务名称/), { target: { value: "喷涂车架" } });
    fireEvent.change(screen.getByLabelText(/任务编号/), { target: { value: "TASK-202607-002" } });
    fireEvent.change(screen.getByLabelText(/所属计划 ID/), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText(/执行工序 ID/), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText(/任务数量/), { target: { value: "120" } });
    fireEvent.change(screen.getByLabelText(/计划开始时间/), { target: { value: "2026-07-30T08:00" } });
    fireEvent.change(screen.getByLabelText(/计划结束时间/), { target: { value: "2026-07-30T18:00" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/task/execution/add/", expect.objectContaining({ method: "POST" })));

    expect(await screen.findByText("车架焊接")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "开始任务" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/task/execution/start/4/", expect.objectContaining({ method: "POST" })));

    expect(await screen.findByText("车架焊接")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "编辑工单" }));
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/task/execution/edit/4/", expect.objectContaining({ method: "POST" })));
  });

  it("offers completion and suspension actions for an active task", async () => {
    const item = { id: 4, name: "车架焊接", code: "TASK-202607-001", status: 2, status_display: "进行中", quantity: "120.00", completed_quantity: "40.00", completion_rate: 33.33 };
    const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("datalist") ? { code: 0, count: 1, data: [item] } : { code: 0, msg: "操作成功", data: null } }));
    vi.stubGlobal("fetch", fetchMock);
    render(<ProductionTasksConsole />);

    expect(await screen.findByRole("button", { name: "完成任务" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "完成任务" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/task/execution/complete/4/", expect.objectContaining({ method: "POST" })));

    fireEvent.click(screen.getByRole("button", { name: "挂起任务" }));
    fireEvent.change(await screen.findByLabelText("挂起原因"), { target: { value: "设备检修" } });
    fireEvent.click(screen.getByRole("button", { name: "确认挂起" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/task/execution/suspend/4/", expect.objectContaining({ method: "POST" })));
  });
});
