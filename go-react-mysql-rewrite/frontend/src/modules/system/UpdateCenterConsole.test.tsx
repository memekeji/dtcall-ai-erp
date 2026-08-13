import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { UpdateCenterConsole } from "./UpdateCenterConsole";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
it("loads the current version and update status", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ success: true, data: { current_version: "1.0.0", latest_version: "1.1.0", update_available: true, can_rollback: true } }) }));
  render(<UpdateCenterConsole />);
  expect(await screen.findByText("最新版本 1.1.0")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "执行在线更新" })).toBeInTheDocument();
});
