import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionStatisticsConsole } from "./ProductionStatisticsConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("loads the production performance statistics dashboard", async () => {
  vi.stubGlobal("fetch", vi.fn(async (path: string) => ({ ok: true, json: async () => ({ code: 0, data: responseFor(path) }) })));
  render(<ProductionStatisticsConsole />);
  expect(await screen.findByText("生产绩效分析")).toBeInTheDocument();
  expect((await screen.findAllByText("80.00%")).length).toBeGreaterThan(0);
  expect(await screen.findByText("数控机床")).toBeInTheDocument();
  expect(await screen.findByText("张工")).toBeInTheDocument();
});

function responseFor(path: string) {
  if (path.includes("summary")) return { plans: { total: 4, completed: 2, completion_rate: 50 }, tasks: { total: 8, completed: 5 }, production: { total_quantity: 100, completed_quantity: 80, qualified_quantity: 76, completion_rate: 80, quality_rate: 95 } };
  if (path.includes("trend")) return [{ date: "2026-07-01", completed_quantity: 80, qualified_quantity: 76, quality_rate: 95 }];
  if (path.includes("quality")) return { summary: { total_checks: 3, overall_quality_rate: 95, defect_rate: 5 }, defect_distribution: [{ defect: "气孔", count: 2 }] };
  if (path.includes("equipment")) return [{ equipment_id: 1, equipment_name: "数控机床", total_tasks: 3, utilization_rate: 50, oee: 80 }];
  if (path.includes("labor")) return [{ user_id: 1, user_name: "张工", completed_tasks: 2, avg_output_per_hour: 10, quality_rate: 99 }];
  if (path.includes("cost")) return { total_cost: 1200, unit_cost: 15, material_cost: { total: 800 }, labor_cost: { total: 300 }, overhead_cost: { total: 100 } };
  return { total_completed: 2, on_time_count: 1, on_time_rate: 50, delayed_count: 1 };
}
