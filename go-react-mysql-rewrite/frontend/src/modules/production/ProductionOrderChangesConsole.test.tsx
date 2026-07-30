import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionOrderChangesConsole } from "./ProductionOrderChangesConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists, creates, reviews and executes production order changes", async () => {
  let reviewed = false;
  const fetcher = vi.fn((path: string) => { if (path.includes("/review/")) reviewed = true; return Promise.resolve({ ok: true, json: async () => ({ code: 0, data: path === "/production/api/order-change/" ? [{ id: 8, code: "POC-001", production_plan_id: 3, production_plan_name: "铝板生产", change_type: "quantity", change_reason: "客户追加", old_value: { quantity: 10 }, new_value: { quantity: 20 }, status: reviewed ? 2 : 1, create_time: "2026-07-30 10:00:00" }] : [] }) }); });
  vi.stubGlobal("fetch", fetcher);
  render(<ProductionOrderChangesConsole />);
  expect(await screen.findByText("POC-001")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "审核变更" }));
  await waitFor(() => expect(fetcher).toHaveBeenCalledWith("/production/api/order-change/8/review/", expect.objectContaining({ method: "POST" })));
  fireEvent.click(screen.getByRole("button", { name: "执行变更" }));
  await waitFor(() => expect(fetcher).toHaveBeenCalledWith("/production/api/order-change/8/execute/", expect.objectContaining({ method: "POST" })));
});

it("creates a production order change with JSON values", async () => {
  const fetcher = vi.fn(() => Promise.resolve({ ok: true, json: async () => ({ code: 0, data: [] }) }));
  vi.stubGlobal("fetch", fetcher);
  render(<ProductionOrderChangesConsole />);
  await screen.findByText("暂无生产订单变更");
  fireEvent.click(screen.getByRole("button", { name: "新增变更" }));
  fireEvent.change(screen.getByLabelText("生产计划 ID"), { target: { value: "3" } });
  fireEvent.change(screen.getByLabelText("变更类型"), { target: { value: "quantity" } });
  fireEvent.change(screen.getByLabelText("变更原因"), { target: { value: "客户追加" } });
  fireEvent.change(screen.getByLabelText("变更后值 JSON"), { target: { value: '{"quantity":20}' } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await waitFor(() => expect(fetcher).toHaveBeenCalledWith("/production/api/order-change/", expect.objectContaining({ method: "POST", body: expect.stringContaining('"quantity":20') })));
});
