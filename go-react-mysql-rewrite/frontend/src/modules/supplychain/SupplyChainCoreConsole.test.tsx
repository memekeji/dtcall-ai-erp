import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SupplyChainCoreConsole } from "./SupplyChainCoreConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("lists outsource operations and triggers completeness check", async () => {
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => ({ ok: true, json: async () => responseFor(path, init) })); vi.stubGlobal("fetch", fetchMock); render(<SupplyChainCoreConsole />);
  expect(await screen.findByText("OIO-001")).toBeInTheDocument(); fireEvent.click(screen.getByRole("button", { name: "齐套校验" })); await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/supply-chain/api/outsource/1/check/", expect.objectContaining({ method: "POST" })));
});
it("loads inventory analysis and shows high medium risk summary", async () => {
  const fetchMock = vi.fn(async (path: string, init?: RequestInit) => ({ ok: true, json: async () => responseFor(path, init) }));
  vi.stubGlobal("fetch", fetchMock);

  render(<SupplyChainCoreConsole />);

  expect(await screen.findByText("高风险库存")).toBeInTheDocument();
  expect(screen.getByText("1 项")).toBeInTheDocument();
  expect(screen.getByText("中风险库存")).toBeInTheDocument();
  expect(screen.getByText("2 项")).toBeInTheDocument();
  expect(screen.getByText("铝板")).toBeInTheDocument();
  expect(screen.getByText("低于安全库存")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledWith("/supply-chain/api/inventory-analysis/", expect.objectContaining({ credentials: "include" }));
});
function responseFor(path: string, init?: RequestInit) { if (path === "/supply-chain/api/dashboard/") return { code: 0, data: { outsource_shortage_count: 1, pr_manual_review_count: 0, price_exception_count: 0, sample_pending_pickup_count: 0 } }; if (path === "/supply-chain/api/inventory-analysis/") return { code: 0, data: { high_risk_count: 1, medium_risk_count: 2, total_items: 5, risk_rows: [{ item_name: "铝板", item_code: "MAT-001", available_quantity: 2, safety_stock: 10, reorder_point: 15, risk_level: "high", status: "低于安全库存", coverage_gap: 8 }] } }; if (path === "/supply-chain/api/outsource/") return { code: 0, data: [{ id: 1, code: "OIO-001", status: "draft", quantity: 10 }] }; if (init?.method === "POST") return { code: 0, data: {} }; return { code: 0, data: [] }; }
