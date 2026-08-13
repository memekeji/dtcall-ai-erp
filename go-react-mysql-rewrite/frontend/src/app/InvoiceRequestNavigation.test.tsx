import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";

afterEach(() => { cleanup(); window.location.hash = ""; vi.unstubAllGlobals(); });

it("renders invoice requests from the finance invoice request hash", async () => {
  window.location.hash = "#invoice-requests";
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [] }) }));
  render(<App />);
  expect(await screen.findByRole("heading", { name: "开票申请" })).toBeInTheDocument();
});
