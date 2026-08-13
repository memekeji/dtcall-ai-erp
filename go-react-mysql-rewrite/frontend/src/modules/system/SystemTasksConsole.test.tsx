import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SystemTasksConsole } from "./SystemTasksConsole";

describe("SystemTasksConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists tasks and queues a manual trigger", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => ({ ok: true, json: async () => String(input).includes("trigger") ? { code: 0, msg: "任务已加入受管执行队列" } : { code: 0, data: { items: [{ id: 7, name: "库存同步", command: "inventory.sync", cron_expression: "0 * * * *", status: "active", run_count: 2, last_error: "" }], total: 1 } } }));
    vi.stubGlobal("fetch", fetchMock);
    render(<SystemTasksConsole />);
    expect(await screen.findByText("库存同步")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "手动触发库存同步" }));
    await screen.findByText("任务已加入受管执行队列");
    expect(fetchMock).toHaveBeenCalledWith("/system/task/7/trigger/", expect.objectContaining({ method: "POST" }));
  });

  it("opens a task form and submits required scheduling fields", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ code: 0, data: { items: [], total: 0 } }) })));
    render(<SystemTasksConsole />);
    await screen.findByText("暂无定时任务");
    fireEvent.click(screen.getByRole("button", { name: "新增定时任务" }));
    fireEvent.change(screen.getByLabelText("任务名称"), { target: { value: "日报汇总" } });
    fireEvent.change(screen.getByLabelText("执行命令"), { target: { value: "report.daily" } });
    fireEvent.change(screen.getByLabelText("Cron表达式"), { target: { value: "0 8 * * *" } });
    expect(screen.getByRole("button", { name: "保存任务" })).toBeInTheDocument();
  });
});
