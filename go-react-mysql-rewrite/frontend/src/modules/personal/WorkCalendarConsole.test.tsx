import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WorkCalendarConsole } from "./WorkCalendarConsole";

describe("WorkCalendarConsole", () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it("loads month records and requests the selected previous month", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 1, data: [{ id: 6, title: "客户访谈", work_date: "2026-07-28", start_time: "09:00", end_time: "10:30", duration: 1.5, progress: 80 }] }) })
      .mockResolvedValueOnce({ ok: true, json: async () => ({ code: 0, count: 0, data: [] }) });
    vi.stubGlobal("fetch", fetchMock);

    render(<WorkCalendarConsole initialDate={new Date(2026, 6, 1)} />);

    expect(await screen.findByText(/客户访谈/)).toBeInTheDocument();
    expect(screen.getByText(/2026\s*年\s*7\s*月/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "上月" }));
    await screen.findByText(/2026\s*年\s*6\s*月/);
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/personal/workcalendar/?year=2026&month=7", expect.anything());
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/personal/workcalendar/?year=2026&month=6", expect.anything());
  });
});
