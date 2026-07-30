import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TaskConsole } from "./TaskConsole";

describe("TaskConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads project tasks and posts task create, edit, and delete actions", async () => {
    const item = { id: 7, title: "交付报价方案", description: "整理报价明细", status: 2, status_display: "进行中", priority: 4, priority_display: "紧急", progress: 35, project_id: 5, project_name: "华东项目", assignee_id: 12, assignee_name: "张三", start_date: "2026-07-01", end_date: "2026-07-31", estimated_hours: 16, actual_hours: 2.5 };
    const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("datalist") ? { code: 0, count: 1, data: [item] } : { code: 0, data: { id: 8 } } }));
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("confirm", vi.fn(() => true));
    render(<TaskConsole />);

    expect(await screen.findByText("交付报价方案")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新增任务" }));
    fireEvent.change(screen.getByLabelText(/任务标题/), { target: { value: "准备验收材料" } });
    fireEvent.change(screen.getByLabelText(/开始日期/), { target: { value: "2026-08-01" } });
    fireEvent.change(screen.getByLabelText(/结束日期/), { target: { value: "2026-08-05" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/task/add/", expect.objectContaining({ method: "POST" })));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    expect(await screen.findByText("交付报价方案")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "编辑任务" }));
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/task/7/edit/", expect.objectContaining({ method: "POST" })));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    expect(await screen.findByText("交付报价方案")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "删除任务" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/task/7/delete/", expect.objectContaining({ method: "POST" })));
  });

  it("loads work hours and posts work-hour create, edit, and delete actions", async () => {
    const item = { id: 11, task_id: 7, task_title: "交付报价方案", user_id: 9, user_name: "张三", work_date: "2026-07-28", hours: 2.5, description: "梳理报价明细" };
    const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("workhour/datalist") ? { code: 0, count: 1, data: [item] } : path.includes("datalist") ? { code: 0, count: 0, data: [] } : { code: 0, data: { id: 12 } } }));
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("confirm", vi.fn(() => true));
    render(<TaskConsole />);

    await screen.findByText("暂无任务");
    fireEvent.click(screen.getByRole("button", { name: "工时记录" }));
    expect(await screen.findByText("梳理报价明细")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "记录工时" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/任务 ID/), { target: { value: "7" } });
    fireEvent.change(within(dialog).getByLabelText(/工作日期/), { target: { value: "2026-07-28" } });
    fireEvent.change(within(dialog).getByLabelText(/工作时长/), { target: { value: "2.5" } });
    fireEvent.submit(dialog.querySelector("form")!);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/task/workhour/add/", expect.objectContaining({ method: "POST" })));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    expect(await screen.findByText("梳理报价明细")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "编辑工时" }));
    fireEvent.submit(screen.getByRole("dialog").querySelector("form")!);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/task/workhour/11/edit/", expect.objectContaining({ method: "POST" })));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    expect(await screen.findByText("梳理报价明细")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "删除工时" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/task/workhour/11/delete/", expect.objectContaining({ method: "POST" })));
  });
});
