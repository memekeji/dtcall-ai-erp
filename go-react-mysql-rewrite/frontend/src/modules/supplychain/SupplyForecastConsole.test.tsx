import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SupplyForecastConsole } from "./SupplyForecastConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists forecasts and runs a material preparation review", async () => {
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => ({ ok: true, json: async () => responseFor(path, init) }));
  vi.stubGlobal("fetch", fetchMock);
  render(<SupplyForecastConsole />);
  expect(await screen.findByText("耳机旺季预测")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "生成预测" }));
  fireEvent.change(screen.getByLabelText("预测需求量"), { target: { value: "300" } });
  fireEvent.change(screen.getByLabelText("日均需求"), { target: { value: "7.14" } });
  fireEvent.click(screen.getByRole("button", { name: "生成并发起评审" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/supply-chain/api/forecasts/1/run/", expect.objectContaining({ method: "POST" })));
  expect(await screen.findByText("建议备料 160.00")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "通过评审" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/supply-chain/api/forecasts/review/9/", expect.objectContaining({ method: "POST" })));
});

function responseFor(path: string, init?: RequestInit) {
  if (path === "/supply-chain/api/forecasts/") return { code: 0, data: [{ id: 1, code: "DFP-001", name: "耳机旺季预测", product_name: "蓝牙耳机", period_start: "2026-08-01", period_end: "2026-08-31", status: "draft", version: "1.0" }] };
  if (path.includes("/run/")) return { code: 0, data: { result: { id: 8, predicted_quantity: 300, safety_stock: 50, recommended_quantity: 160, confidence: 80, risk_level: "high" }, review: { id: 9, code: "MPR-001", status: "pending" } } };
  if (path.includes("/review/")) return { code: 0, data: { id: 9, status: "approved" } };
  if (init?.method === "POST") return { code: 0, data: { id: 2 } };
  return { code: 0, data: [] };
}
