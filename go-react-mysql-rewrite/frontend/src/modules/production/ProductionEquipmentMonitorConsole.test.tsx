import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionEquipmentMonitorConsole } from "./ProductionEquipmentMonitorConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("shows realtime equipment state and acknowledges alerts", async () => {
  const fetcher = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("monitor/realtime") ? { code: 0, data: [{ equipment: { id: 1, code: "EQ-01", name: "焊机", status: 1 }, monitoring_status: "active", latest_data: { metric_name: "temperature", metric_value: "68", metric_unit: "C" }, alerts: [] }] } : path.includes("alert/") && !path.includes("acknowledge") ? { code: 0, data: [{ id: "alarm-1", equipment_id: 1, name: "温度过高", severity: "high", message: "设备温度异常", acknowledged: false }] } : { code: 0, data: null } }));
  vi.stubGlobal("fetch", fetcher);
  render(<ProductionEquipmentMonitorConsole />);
  expect(await screen.findByText("EQ-01")).toBeInTheDocument();
  expect(await screen.findByText("温度过高")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "确认告警" }));
  await waitFor(() => expect(fetcher).toHaveBeenCalledWith("/production/api/alert/acknowledge/alarm-1/", expect.objectContaining({ method: "POST" })));
});
