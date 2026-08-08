import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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

it("shows the Python monitor overview with collection fallback and task progress", async () => {
	const fetcher = vi.fn(async (path: string) => ({ ok: true, json: async () => path.includes("monitor/realtime") ? { code: 0, data: [{ equipment: { id: 2, code: "EQ-02", name: "装配线", status: 2, status_display: "维修中", location: "A区", department: "制造部", responsible_person: "张工" }, monitoring_status: "inactive", current_task: { name: "装配订单", code: "TASK-02", progress: 42, assignee: "李工" }, latest_data: { parameter_name: "temperature", parameter_value: 88, unit: "C", is_normal: false }, alerts: [{ id: "alert-2", acknowledged: false }] }] } : { code: 0, data: [] } }));
	vi.stubGlobal("fetch", fetcher);
	render(<ProductionEquipmentMonitorConsole />);
	expect(await screen.findByText("设备总数")).toBeInTheDocument();
	expect(screen.getAllByText("维修中").length).toBeGreaterThan(1);
	expect(screen.getByText("制造部 / 张工")).toBeInTheDocument();
	expect(screen.getByText("装配订单")).toBeInTheDocument();
	expect(screen.getByText("temperature: 88 C")).toBeInTheDocument();
});

it("subscribes to monitor events and applies equipment and alert changes", async () => {
	class FakeEventSource {
		static instances: FakeEventSource[] = [];
		listeners = new Map<string, (event: MessageEvent) => void>();
		url: string;
		constructor(url: string) { this.url = url; FakeEventSource.instances.push(this); }
		addEventListener(type: string, listener: (event: MessageEvent) => void) { this.listeners.set(type, listener); }
		close() {}
		emit(type: string, data: unknown) { this.listeners.get(type)?.({ data: JSON.stringify(data) } as MessageEvent); }
	}
	vi.stubGlobal("EventSource", FakeEventSource);
	vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ code: 0, data: [] }) })));
	render(<ProductionEquipmentMonitorConsole />);
	await screen.findByText("设备总数");
	const stream = FakeEventSource.instances[0];
	expect(stream.url).toBe("/production/api/monitor/stream/");
	act(() => stream.emit("equipment_update", { equipment_id: 3, data: { equipment: { id: 3, code: "EQ-03", name: "数控机", status: 1 }, monitoring_status: "active", alerts: [] } }));
	expect(screen.getByText("EQ-03")).toBeInTheDocument();
	act(() => stream.emit("alert_notification", { id: "alarm-3", equipment_id: 3, name: "设备离线", message: "设备已离线", severity: "high", acknowledged: false }));
	expect(screen.getByText("设备离线")).toBeInTheDocument();
});
