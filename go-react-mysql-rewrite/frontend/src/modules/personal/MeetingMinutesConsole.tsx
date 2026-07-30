import { useCallback, useEffect, useState } from "react";
import {
  CircleAlert,
  Download,
  Eye,
  FileText,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type Minute = {
  id: number;
  title: string;
  meeting_type: string;
  meeting_date: string;
  location: string;
  host: string;
  attendees: string;
  content: string;
  decisions: string;
  action_items: string;
  attachments: string;
  is_public: boolean;
  recorder_name: string;
};
type Values = Record<string, string>;
const types: Array<[string, string]> = [
  ["regular", "例会"],
  ["project", "项目会议"],
  ["training", "培训会议"],
  ["review", "评审会议"],
  ["emergency", "紧急会议"],
  ["other", "其他"],
];

export function MeetingMinutesConsole() {
  const [items, setItems] = useState<Minute[]>([]),
    [count, setCount] = useState(0),
    [search, setSearch] = useState(""),
    [meetingType, setMeetingType] = useState(""),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [editing, setEditing] = useState<Minute | null | undefined>(undefined),
    [viewing, setViewing] = useState<Minute | undefined>();
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ search, meeting_type: meetingType });
      const response = await api<LegacyResponse<Minute[]>>(
        `/personal/minutes/?${params}`,
      );
      if (response.code !== 0)
        throw new Error(response.msg ?? "会议纪要加载失败");
      setItems(response.data ?? []);
      setCount(response.count ?? 0);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "会议纪要加载失败");
    } finally {
      setLoading(false);
    }
  }, [search, meetingType]);
  useEffect(() => {
    void load();
  }, [load]);
  async function save(values: Values) {
    try {
      const path = editing
        ? `/personal/minutes/${editing.id}/edit/`
        : "/personal/minutes/add/";
      const response = await formPost(path, values);
      if (response.code !== 0) throw new Error(response.msg ?? "保存失败");
      setNotice(response.msg ?? "会议纪要保存成功！");
      setEditing(undefined);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败");
    }
  }
  async function remove(item: Minute) {
    if (!window.confirm(`删除会议纪要“${item.title}”？`)) return;
    try {
      const response = await formPost(
        `/personal/minutes/${item.id}/delete/`,
        {},
      );
      if (response.code !== 0) throw new Error(response.msg ?? "删除失败");
      setNotice(response.msg ?? "会议纪要删除成功！");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "删除失败");
    }
  }
  return (
    <div className="resource-page">
      <div className="resource-heading">
        <div>
          <p className="eyebrow">个人办公</p>
          <h1 className="page-title">会议纪要</h1>
          <span className="resource-count">当前 {count} 条</span>
        </div>
        <button
          type="button"
          className="primary-command"
          onClick={() => setEditing(null)}
        >
          <Plus size={16} />
          新建会议纪要
        </button>
      </div>
      <div className="tool-row">
        <label className="search-field">
          <Search size={16} />
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="搜索会议主题或内容"
          />
        </label>
        <label className="status-select">
          <select
            aria-label="会议类型"
            value={meetingType}
            onChange={(event) => setMeetingType(event.target.value)}
          >
            <option value="">全部类型</option>
            {types.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="icon-button"
          title="刷新列表"
          onClick={() => void load()}
        >
          <RefreshCw size={17} />
        </button>
      </div>
      {notice ? (
        <div className="notice" role="status">
          {notice}
        </div>
      ) : null}
      {error ? (
        <div className="error-state" role="alert">
          <CircleAlert size={18} />
          <span>{error}</span>
          <button type="button" onClick={() => void load()}>
            重试
          </button>
        </div>
      ) : null}
      <div className="data-frame">
        <table>
          <thead>
            <tr>
              <th>会议主题</th>
              <th>类型</th>
              <th>时间地点</th>
              <th>主持人 / 记录人</th>
              <th>公开</th>
              <th aria-label="操作" />
            </tr>
          </thead>
          <tbody>
            {items.length ? (
              items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <strong>{item.title}</strong>
                    <small className="truncate-cell">{item.content}</small>
                  </td>
                  <td>{typeLabel(item.meeting_type)}</td>
                  <td>
                    {formatDate(item.meeting_date)}
                    <small>{item.location || "未指定地点"}</small>
                  </td>
                  <td>
                    {item.host || "未指定"}
                    <small>{item.recorder_name || "-"}</small>
                  </td>
                  <td>
                    <span
                      className={`status-badge ${item.is_public ? "is-active" : "is-inactive"}`}
                    >
                      {item.is_public ? "公开" : "非公开"}
                    </span>
                  </td>
                  <td className="table-actions">
                    <button
                      type="button"
                      className="table-icon"
                      title="查看纪要"
                      onClick={() => setViewing(item)}
                    >
                      <Eye size={15} />
                    </button>
                    <a
                      className="table-icon"
                      title="下载会议纪要"
                      aria-label="下载会议纪要"
                      href={`/personal/minutes/download/${item.id}/`}
                    >
                      <Download size={15} />
                    </a>
                    <button
                      type="button"
                      className="table-icon"
                      title="编辑纪要"
                      onClick={() => setEditing(item)}
                    >
                      <Pencil size={15} />
                    </button>
                    <button
                      type="button"
                      className="table-icon danger"
                      title="删除纪要"
                      onClick={() => void remove(item)}
                    >
                      <Trash2 size={15} />
                    </button>
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td className="empty-cell" colSpan={6}>
                  {loading ? "正在加载..." : "暂无会议纪要"}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {editing !== undefined ? (
        <MinuteDialog
          item={editing}
          onClose={() => setEditing(undefined)}
          onSave={save}
        />
      ) : null}
      {viewing ? (
        <MinuteDetail item={viewing} onClose={() => setViewing(undefined)} />
      ) : null}
    </div>
  );
}
function MinuteDialog({
  item,
  onClose,
  onSave,
}: {
  item: Minute | null;
  onClose: () => void;
  onSave: (values: Values) => Promise<void>;
}) {
  const [saving, setSaving] = useState(false);
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    try {
      const values = Object.fromEntries(
        new FormData(event.currentTarget).entries(),
      ) as Values;
      if (
        !(
          event.currentTarget.elements.namedItem(
            "is_public",
          ) as HTMLInputElement
        ).checked
      )
        values.is_public = "false";
      await onSave(values);
    } finally {
      setSaving(false);
    }
  }
  return (
    <div className="modal-backdrop">
      <section
        className="form-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="minute-title"
      >
        <header>
          <div>
            <p className="eyebrow">个人办公</p>
            <h2 id="minute-title">{item ? "编辑会议纪要" : "新建会议纪要"}</h2>
          </div>
          <button
            type="button"
            className="icon-button"
            title="关闭"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </header>
        <form onSubmit={submit}>
          <div className="form-grid">
            <label className="form-field">
              <span>
                会议主题 <b>*</b>
              </span>
              <input name="title" required defaultValue={item?.title} />
            </label>
            <label className="form-field">
              <span>会议类型</span>
              <select
                name="meeting_type"
                defaultValue={item?.meeting_type ?? "regular"}
              >
                {types.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="form-field">
              <span>
                会议时间 <b>*</b>
              </span>
              <input
                name="meeting_date"
                type="datetime-local"
                required
                defaultValue={item?.meeting_date}
              />
            </label>
            <label className="form-field">
              <span>会议地点</span>
              <input name="location" defaultValue={item?.location} />
            </label>
            <label className="form-field">
              <span>主持人</span>
              <input name="host" defaultValue={item?.host} />
            </label>
            <label className="form-field">
              <span>参会人员</span>
              <input
                name="attendees"
                defaultValue={item?.attendees}
                placeholder="多人用逗号分隔"
              />
            </label>
          </div>
          <label className="form-field">
            <span>会议内容</span>
            <textarea name="content" rows={4} defaultValue={item?.content} />
          </label>
          <label className="form-field">
            <span>会议决议</span>
            <textarea
              name="decisions"
              rows={3}
              defaultValue={item?.decisions}
            />
          </label>
          <label className="form-field">
            <span>行动项</span>
            <textarea
              name="action_items"
              rows={3}
              defaultValue={item?.action_items}
            />
          </label>
          <label className="form-field">
            <span>附件信息</span>
            <textarea
              name="attachments"
              rows={2}
              defaultValue={item?.attachments}
            />
          </label>
          <label className="check-field">
            <input
              name="is_public"
              type="checkbox"
              defaultChecked={item?.is_public ?? true}
            />
            公开给所有员工查看
          </label>
          <footer>
            <button
              type="button"
              className="secondary-command"
              onClick={onClose}
            >
              取消
            </button>
            <button type="submit" className="primary-command" disabled={saving}>
              {saving ? "保存中..." : "保存"}
            </button>
          </footer>
        </form>
      </section>
    </div>
  );
}
function MinuteDetail({
  item,
  onClose,
}: {
  item: Minute;
  onClose: () => void;
}) {
  return (
    <div className="modal-backdrop">
      <section className="form-dialog" role="dialog" aria-modal="true">
        <header>
          <div>
            <p className="eyebrow">
              {typeLabel(item.meeting_type)} · {formatDate(item.meeting_date)}
            </p>
            <h2>{item.title}</h2>
          </div>
          <button
            type="button"
            className="icon-button"
            title="关闭"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </header>
        <div className="report-detail">
          <p>
            <strong>地点：</strong>
            {item.location || "未指定"}　<strong>主持人：</strong>
            {item.host || "未指定"}
          </p>
          <p>
            <strong>参会人员：</strong>
            {item.attendees || "未指定"}
          </p>
          <h3>会议内容</h3>
          <p>{item.content || "暂无"}</p>
          {item.decisions ? (
            <>
              <h3>会议决议</h3>
              <p>{item.decisions}</p>
            </>
          ) : null}
          {item.action_items ? (
            <>
              <h3>行动项</h3>
              <p>{item.action_items}</p>
            </>
          ) : null}
        </div>
      </section>
    </div>
  );
}
function typeLabel(value: string) {
  return types.find(([key]) => key === value)?.[1] ?? value;
}
function formatDate(value: string) {
  return value ? value.replace("T", " ").slice(0, 16) : "-";
}
