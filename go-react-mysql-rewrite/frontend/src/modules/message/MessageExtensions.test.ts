import { describe, expect, it, vi } from "vitest";
import { executeCardAction, loadCollaboration, loadMessageCategories, loadMessageStats, loadNotificationPreference, loadShareContent, recallConversationMessage, updateNotificationPreference } from "./MessageExtensions";

describe("message compatibility APIs", () => {
  it("uses Django-compatible routes for categories, preferences and stats", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ code: 200, data: {} }) });
    vi.stubGlobal("fetch", fetchMock);
    await loadMessageCategories("审批");
    await loadNotificationPreference();
    await updateNotificationPreference({ notify_task: false });
    await loadMessageStats();
    expect(fetchMock.mock.calls.map(([path]) => path)).toEqual([
      "/message/categories/?search=%E5%AE%A1%E6%89%B9",
      "/message/preferences/",
      "/message/preferences/update_settings/",
      "/message/stats/",
    ]);
  });

  it("exposes recall, collaboration, share and card action calls", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ success: true }) });
    vi.stubGlobal("fetch", fetchMock);
    await recallConversationMessage(7, 10);
    await loadCollaboration(2);
    await loadShareContent("project", "alpha");
    await executeCardAction({ action: "view", module: "project", item_id: 8 });
    expect(fetchMock.mock.calls.map(([path]) => path)).toEqual([
      "/message/conversations/7/messages/10/recall/",
      "/message/collaboration/?target_user_id=2",
      "/message/share/content/?module=project&search=alpha",
      "/message/card/action/",
    ]);
  });
});
