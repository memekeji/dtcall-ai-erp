import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PersonalTasksConsole } from "./PersonalTasksConsole";

describe("PersonalTasksConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it("loads personal tasks and toggles completion through the legacy path", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, title: "整理周报", description: "", priority: 3, status: "todo", progress: 0 }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { id: 4, status: "completed", progress: 100 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<PersonalTasksConsole />);
    expect(await screen.findByText("整理周报")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "标记完成" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/personal/task/4/toggle/", expect.objectContaining({ method: "POST" }));
  });

  it("posts a new personal task through the legacy add path", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { id: 5 } }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<PersonalTasksConsole />);
    await screen.findByText("暂无任务");
    fireEvent.click(screen.getByRole("button", { name: "新增任务" }));
    fireEvent.change(screen.getByLabelText(/任务标题/), { target: { value: "跟进客户" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/personal/task/add/", expect.objectContaining({ method: "POST" }));
  });

  it("edits all personal task fields through the legacy edit path", async () => {
    const item = { id: 5, title: "跟进客户", description: "电话回访", priority: 3, status: "in_progress", progress: 30, due_date: "2026-07-31T18:00", estimated_hours: 4.5, actual_hours: 1 };
    const fetchMock = vi.fn().mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [item] }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, msg: "任务保存成功" }) }).mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<PersonalTasksConsole />);
    expect(await screen.findByText("跟进客户")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "编辑任务" }));
    expect(screen.getByLabelText(/截止时间/)).toHaveValue("2026-07-31T18:00");
    expect(screen.getByLabelText(/预估工时/)).toHaveValue(4.5);
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/personal/task/5/edit/", expect.objectContaining({ method: "POST" }));
  });
});
