import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProductionDataPipelineConsole } from "./ProductionDataPipelineConsole";

const api = vi.fn();
vi.mock("../../shared/api/client", () => ({ api: (...args: unknown[]) => api(...args) }));

describe("ProductionDataPipelineConsole", () => {
  afterEach(() => { cleanup(); api.mockReset(); });

  it("新建数据源并使用默认采集参数", async () => {
    api.mockResolvedValue({ code: 0, data: [] });
    render(<ProductionDataPipelineConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "新建数据源" }));
    fireEvent.change(screen.getByLabelText("数据源名称"), { target: { value: "车间 PLC" } });
    fireEvent.change(screen.getByLabelText("数据源编码"), { target: { value: "PLC-01" } });
    fireEvent.change(screen.getByLabelText("数据源类型"), { target: { value: "iot" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/production/api/data-sources/", expect.objectContaining({ method: "POST", body: expect.stringContaining('"timeout":30') })));
  });

  it("触发采集任务", async () => {
    api.mockResolvedValue({ code: 0, data: [{ id: 4, name: "每分钟采集", task_type: "scheduled", source_ids: [1], is_active: true }] });
    render(<ProductionDataPipelineConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "采集任务" }));
    fireEvent.click(await screen.findByRole("button", { name: "触发任务" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/production/api/data-collection-tasks/4/trigger/", { method: "POST" }));
  });
});
