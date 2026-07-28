import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { PersonalTasksConsole } from "./PersonalTasksConsole";

describe("PersonalTasksConsole", () => {
  it("loads personal tasks and toggles completion through the legacy path", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 4, title: "整理周报", description: "", priority: 3, status: "todo", progress: 0 }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, data: { id: 4, status: "completed", progress: 100 } }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);
    render(<PersonalTasksConsole />);
    expect(await screen.findByText("整理周报")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "标记完成" }));
    await screen.findByRole("status");
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/personal/task/4/toggle/", expect.objectContaining({ method: "POST" }));
  });
});
