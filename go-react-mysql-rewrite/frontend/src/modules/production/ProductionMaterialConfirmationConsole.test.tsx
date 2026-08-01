import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProductionMaterialConfirmationConsole } from "./ProductionMaterialConfirmationConsole";

describe("ProductionMaterialConfirmationConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("lists and saves both material confirmations and resource consumptions", async () => {
    const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("order-material-confirmation") && !path.includes("/api/plan/") ? { code: 0, data: [{ id: 3, production_plan_id: 8, production_plan_name: "订单A", material_issue_id: 11, material_issue_code: "ISS-001", confirmed_quantity: 4.5, confirm_time: "2026-08-01T10:00:00Z", remarks: "已核对" }] } : path.includes("resource-consumption") ? { code: 0, data: [{ id: 5, production_task_id: 2, production_task_code: "TASK-002", resource_type: "能源", resource_name: "电力", consumed_quantity: 6, unit: "度", cost: 5.2, consumption_time: "2026-08-01T10:30:00Z" }] } : { code: 0, data: [] } }));
    vi.stubGlobal("fetch", fetchMock);
    render(<ProductionMaterialConfirmationConsole />);
    expect(await screen.findByText("ISS-001")).toBeInTheDocument();
    expect(await screen.findByText("能源 / 电力")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "新建材料确认" }));
    fireEvent.change(screen.getByLabelText("生产计划 ID"), { target: { value: "8" } });
    fireEvent.change(screen.getByLabelText("领料单 ID"), { target: { value: "11" } });
    fireEvent.change(screen.getByLabelText("确认数量"), { target: { value: "4.5" } });
    fireEvent.click(screen.getByRole("button", { name: "保存材料确认" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/order-material-confirmation/", expect.objectContaining({ method: "POST" })));
    fireEvent.click(screen.getByRole("button", { name: "新建资源消耗" }));
    fireEvent.change(screen.getByLabelText("生产任务 ID"), { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("资源类型"), { target: { value: "能源" } });
    fireEvent.change(screen.getByLabelText("资源名称"), { target: { value: "电力" } });
    fireEvent.change(screen.getByLabelText("消耗数量"), { target: { value: "6" } });
    fireEvent.change(screen.getByLabelText("单位"), { target: { value: "度" } });
    fireEvent.click(screen.getByRole("button", { name: "保存资源消耗" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/resource-consumption/", expect.objectContaining({ method: "POST" })));
  });
});
