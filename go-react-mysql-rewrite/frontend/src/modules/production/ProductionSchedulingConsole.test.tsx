import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionSchedulingConsole } from "./ProductionSchedulingConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("loads scheduling, bottleneck, gantt and delivery views", async () => {
  vi.stubGlobal("fetch", vi.fn(async (path: string) => ({ ok: true, json: async () => ({ code: 0, data: responseFor(path) }) })));
  render(<ProductionSchedulingConsole />);
  expect(await screen.findByText("生产资源排程")).toBeInTheDocument();
  expect((await screen.findAllByText("紧急任务")).length).toBeGreaterThan(0);
  expect(await screen.findByText("设备A")).toBeInTheDocument();
  expect(await screen.findByText("按期完成")).toBeInTheDocument();
});

function responseFor(path: string) {
  if (path.includes("optimize")) return { strategy: "hybrid", scheduled_tasks: [{ task_id: 2, task_name: "紧急任务", task_code: "T-2", scheduled_start: "2026-08-01T08:00:00Z", scheduled_end: "2026-08-01T09:00:00Z", equipment_name: "设备B", duration_hours: 1 }], optimization_score: 92 };
  if (path.includes("bottleneck")) return { bottleneck_equipment: [{ equipment_id: 1, equipment_name: "设备A", task_count: 3, total_hours: 150, utilization_rate: 93.75 }], bottleneck_procedures: [{ procedure_id: 1, procedure_name: "切削", task_count: 3 }] };
  if (path.includes("gantt")) return { tasks: [{ id: 2, name: "紧急任务", start: "2026-08-01T08:00:00Z", end: "2026-08-01T09:00:00Z", equipment: "设备B", progress: 0 }] };
  return [{ plan_id: 1, predicted_rate: 80, confidence: 70, predicted_date: "2026-08-02T12:00:00Z", status: "on_time", factors: ["当前排程预计可按期完成"] }];
}
