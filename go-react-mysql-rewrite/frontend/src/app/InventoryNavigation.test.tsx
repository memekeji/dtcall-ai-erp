import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "./App";

afterEach(() => {
  cleanup();
  window.location.hash = "";
  vi.unstubAllGlobals();
});

it("renders purchase orders from the inventory purchase hash", async () => {
  window.location.hash = "#inventory-purchases";
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 0, data: [] }) }));
  render(<App />);
  expect(await screen.findByRole("heading", { name: "采购订单" })).toBeInTheDocument();
});
