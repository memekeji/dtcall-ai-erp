import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ProductionQualityConsole } from "./ProductionQualityConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("lists quality checks and submits a check", async () => {
  const fetchMock = vi.fn(async (path: string) => ({ ok: true, json: async () => path === "/production/api/quality/" ? { code: 0, data: [{ id: 1, task_id: 9, task_name: "焊接工单", check_quantity: 100, qualified_quantity: 98, defective_quantity: 2, result: 1, check_time: "2026-07-30T08:00:00Z" }] } : { code: 0, data: { id: 2 } } }));
  vi.stubGlobal("fetch", fetchMock);
  render(<ProductionQualityConsole />);
  expect(await screen.findByText("焊接工单")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "新增检查" }));
  fireEvent.change(screen.getByLabelText("任务 ID"), { target: { value: "9" } });
  fireEvent.change(screen.getByLabelText("检查数量"), { target: { value: "100" } });
  fireEvent.change(screen.getByLabelText("合格数量"), { target: { value: "98" } });
  fireEvent.change(screen.getByLabelText("不合格数量"), { target: { value: "2" } });
  fireEvent.click(screen.getByRole("button", { name: "保存" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith("/production/api/quality/", expect.objectContaining({ method: "POST" })));
});
