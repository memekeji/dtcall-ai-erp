import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ServiceConfigConsole } from "./ServiceConfigConsole";

describe("ServiceConfigConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("creates an AI configuration with every legacy provider available", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input: string) => ({ ok: true, json: async () => input.includes("providers") ? { providers: [{ value: "openai", text: "OpenAI" }, { value: "zhipu", text: "智谱AI" }] } : { code: 0, data: [] } })));
    render(<ServiceConfigConsole />);
    fireEvent.click(await screen.findByRole("button", { name: "新增服务配置" }));
    fireEvent.change(screen.getByRole("combobox", { name: "服务类别" }), { target: { value: "ai" } });
    expect(await screen.findByRole("option", { name: "OpenAI" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "智谱AI" })).toBeInTheDocument();
  });
});
