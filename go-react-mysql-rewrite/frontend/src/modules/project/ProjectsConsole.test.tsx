import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProjectsConsole } from "./ProjectsConsole";

describe("ProjectsConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads projects and sends create, edit, and delete requests through legacy project paths", async () => {
    const item = { id: 7, name: "华东交付", code: "PRJ20260729001", description: "实施与验收", status: 2, status_display: "进行中", priority: 3, priority_display: "高", progress: 45, category_id: 3, category_name: "软件实施", customer_id: 11, customer_name: "杭州数科", manager_id: 9, manager_name: "张三", start_date: "2026-07-01", end_date: "2026-08-31", budget: "120000.00", actual_cost: "34000.00", task_total: 3, task_completed: 1 };
    const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("datalist") ? { code: 0, count: 1, data: [item] } : path.includes(`/detail/${item.id}/`) ? { code: 0, data: { project: item, members: [] } } : path.includes(`/api/${item.id}/steps/`) ? { code: 0, data: [{ id: 2, name: "实施准备", progress: 20, is_current: true }] } : path.includes(`/api/${item.id}/documents/`) ? { code: 0, data: [{ id: 3, title: "实施方案", content: "交付计划", file_path: "documents/plan.docx" }] } : { code: 0, msg: "项目保存成功", data: { id: 8 } } }));
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("confirm", vi.fn(() => true));
    render(<ProjectsConsole />);

    expect(await screen.findByText("华东交付")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新建项目" }));
    fireEvent.change(screen.getByLabelText(/项目名称/), { target: { value: "华南交付" } });
    fireEvent.change(screen.getByLabelText(/项目编号/), { target: { value: "PRJ20260729002" } });
    fireEvent.change(screen.getByLabelText(/关联客户 ID/), { target: { value: "12" } });
    fireEvent.change(screen.getByLabelText(/开始日期/), { target: { value: "2026-08-01" } });
    fireEvent.change(screen.getByLabelText(/结束日期/), { target: { value: "2026-08-31" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/project/add/", expect.objectContaining({ method: "POST" })));

    expect(await screen.findByText("华东交付")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "查看项目详情" }));
    expect(await screen.findByText("实施准备")).toBeInTheDocument();
    expect(screen.getByText("实施方案")).toBeInTheDocument();

    expect(screen.getByRole("button", { name: "在线编辑实施方案" })).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "关闭" })[1]);
    fireEvent.click(screen.getByRole("button", { name: "编辑项目" }));
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/project/7/edit/", expect.objectContaining({ method: "POST" })));

    expect(await screen.findByText("华东交付")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "删除项目" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/project/7/delete/", expect.objectContaining({ method: "POST" })));
  });

  it("loads the legacy project risk prediction when a project is opened", async () => {
    const item = { id: 7, name: "华东交付", code: "PRJ20260729001", description: "实施与验收", status: 2, status_display: "进行中", priority: 3, priority_display: "高", progress: 45, category_id: 3, category_name: "软件实施", customer_id: 11, customer_name: "杭州数科", manager_id: 9, manager_name: "张三", start_date: "2026-07-01", end_date: "2026-08-31", budget: "120000.00", actual_cost: "34000.00", task_total: 3, task_completed: 1 };
    const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("datalist") ? { code: 0, count: 1, data: [item] } : path.includes("risk-prediction") ? { code: 0, data: { risk_level: "high", risk_score: 78, summary: "存在逾期任务", key_risks: ["里程碑延期"], suggestions: ["立即复核"] } } : path.includes(`/detail/${item.id}/`) ? { code: 0, data: { project: item, members: [] } } : { code: 0, data: [] } }));
    vi.stubGlobal("fetch", fetchMock);
    render(<ProjectsConsole />);

    fireEvent.click(await screen.findByRole("button", { name: "查看项目详情" }));
    expect(await screen.findByText("风险分析")).toBeInTheDocument();
    expect(screen.getByText("高风险")).toBeInTheDocument();
    expect(screen.getByText("里程碑延期")).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/project/api/ai/risk-prediction/7/", expect.objectContaining({ credentials: "include" })));
  });
});
