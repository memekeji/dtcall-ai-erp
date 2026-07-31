import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionCompletionConsole } from "./ProductionCompletionConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists, creates and approves completion reports", async () => {
  const fetcher = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/production/api/completion/" ? { code: 0, data: [{ id: 7, code: "WC-001", production_task_id: 3, report_date: "2026-07-30", reported_quantity: 10, qualified_quantity: 9, defective_quantity: 1, status: 1 }] } : { code: 0, data: [] } }));
  vi.stubGlobal("fetch", fetcher); render(<ProductionCompletionConsole />);
  expect(await screen.findByText("WC-001")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "审核申报" }));
  await waitFor(() => expect(fetcher).toHaveBeenCalledWith("/production/api/completion/7/approve/", expect.objectContaining({ method: "POST" })));
});

it("creates and executes a completion red flush", async () => {
  const fetcher = vi.fn((path: string) => Promise.resolve({ ok: true, json: async () => path === "/production/api/completion/" ? { code: 0, data: [{ id: 7, code: "WC-001", production_task_id: 3, report_date: "2026-07-30", reported_quantity: 10, qualified_quantity: 9, defective_quantity: 1, status: 2 }] } : path === "/production/api/completion-red-flush/" ? { code: 0, data: [{ id: 8, code: "WR-001", completion_report_id: 7, red_flush_date: "2026-07-30", red_flush_reason: "录入错误", red_flush_quantity: 5, status: 2 }] } : { code: 0, data: [] } }));
  vi.stubGlobal("fetch", fetcher); render(<ProductionCompletionConsole />);
  await screen.findByText("WC-001"); fireEvent.click(screen.getByRole("button", { name: "完工红冲" }));
  await screen.findByText("WR-001"); fireEvent.click(screen.getByRole("button", { name: "执行红冲" }));
  await waitFor(() => expect(fetcher).toHaveBeenCalledWith("/production/api/completion-red-flush/8/execute/", expect.objectContaining({ method: "POST" })));
});
