import { useCallback, useEffect, useState } from "react";
import {
  CircleAlert,
  Eye,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";
type Report = {
  id: number;
  title: string;
  report_type: string;
  report_date: string;
  summary: string;
  completed_work: string;
  next_work: string;
  problems: string;
  suggestions: string;
  is_submitted: boolean;
  recipient_count: number;
  recipient_ids: number[];
};
type User = { id: number; name: string; username: string };
type Values = Record<string, string | string[]>;
const types = [
  ["daily", "日报"],
  ["weekly", "周报"],
  ["monthly", "月报"],
  ["project", "项目汇报"],
  ["special", "专项汇报"],
] as const;
export function WorkReportsConsole() {
  const [items, setItems] = useState<Report[]>([]),
    [users, setUsers] = useState<User[]>([]),
    [search, setSearch] = useState(""),
    [kind, setKind] = useState(""),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [loading, setLoading] = useState(true),
    [editing, setEditing] = useState<Report | null | undefined>(undefined),
    [viewing, setViewing] = useState<Report | undefined>();
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await api<LegacyResponse<Report[]>>(
        `/personal/report/?${new URLSearchParams({ search, report_type: kind })}`,
      );
      if (r.code !== 0) throw new Error(r.msg ?? "工作汇报加载失败");
      setItems(r.data ?? []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "工作汇报加载失败");
    } finally {
      setLoading(false);
    }
  }, [search, kind]);
  useEffect(() => {
    void load();
  }, [load]);
  async function open(item: Report | null) {
    try {
      if (!users.length) {
        const r = await api<LegacyResponse<User[]>>(
          "/user/admin/list/?page=1&limit=200&status=1",
        );
        if (r.code !== 0) throw new Error(r.msg ?? "接收人加载失败");
        setUsers(r.data ?? []);
      }
      setEditing(item);
    } catch (e) {
      setError(e instanceof Error ? e.message : "接收人加载失败");
    }
  }
  async function save(values: Values) {
    try {
      const r = await formPost(
        editing
          ? `/personal/report/${editing.id}/edit/`
          : "/personal/report/add/",
        values,
      );
      if (r.code !== 0) throw new Error(r.msg ?? "保存失败");
      setNotice(r.msg ?? "工作汇报保存成功！");
      setEditing(undefined);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败");
    }
  }
  async function remove(item: Report) {
    if (!confirm(`删除汇报“${item.title}”？`)) return;
    const r = await formPost(`/personal/report/${item.id}/delete/`, {});
    if (r.code === 0) {
      setNotice(r.msg ?? "工作汇报删除成功！");
      await load();
    } else setError(r.msg ?? "删除失败");
  }
  return (
    <div className="resource-page">
      <div className="resource-heading">
        <div>
          <p className="eyebrow">个人办公</p>
          <h1 className="page-title">工作汇报</h1>
          <span className="resource-count">当前 {items.length} 条</span>
        </div>
        <button className="primary-command" onClick={() => void open(null)}>
          <Plus size={16} />
          新增汇报
        </button>
      </div>
      <div className="tool-row">
        <label className="search-field">
          <Search size={16} />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索汇报标题"
          />
        </label>
        <label className="status-select">
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">全部类型</option>
            {types.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
        <button
          className="icon-button"
          title="刷新列表"
          onClick={() => void load()}
        >
          <RefreshCw size={16} />
        </button>
      </div>
      {notice ? (
        <div role="status" className="notice">
          {notice}
        </div>
      ) : null}
      {error ? (
        <div role="alert" className="error-state">
          <CircleAlert size={17} />
          {error}
        </div>
      ) : null}
      <div className="data-frame">
        <table>
          <thead>
            <tr>
              <th>汇报标题</th>
              <th>类型</th>
              <th>日期</th>
              <th>接收人数</th>
              <th>状态</th>
              <th aria-label="操作" />
            </tr>
          </thead>
          <tbody>
            {items.length ? (
              items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <strong>{item.title}</strong>
                    <small>{item.summary}</small>
                  </td>
                  <td>{label(item.report_type)}</td>
                  <td>{item.report_date}</td>
                  <td>{item.recipient_count}</td>
                  <td>
                    <span
                      className={`status-badge ${item.is_submitted ? "is-active" : "is-inactive"}`}
                    >
                      {item.is_submitted ? "已提交" : "草稿"}
                    </span>
                  </td>
                  <td className="table-actions">
                    <button
                      className="table-icon"
                      title="查看详情"
                      onClick={() => setViewing(item)}
                    >
                      <Eye size={15} />
                    </button>
                    <button
                      className="table-icon"
                      title="编辑汇报"
                      onClick={() => void open(item)}
                    >
                      <Pencil size={15} />
                    </button>
                    <button
                      className="table-icon danger"
                      title="删除汇报"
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
                  {loading ? "正在加载..." : "暂无工作汇报"}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {editing !== undefined ? (
        <Dialog
          item={editing}
          users={users}
          onClose={() => setEditing(undefined)}
          onSave={save}
        />
      ) : null}
      {viewing ? (
        <Detail item={viewing} onClose={() => setViewing(undefined)} />
      ) : null}
    </div>
  );
}
function Dialog({
  item,
  users,
  onClose,
  onSave,
}: {
  item: Report | null;
  users: User[];
  onClose: () => void;
  onSave: (v: Values) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    try {
      const data = new FormData(e.currentTarget),
        values = Object.fromEntries(data.entries()) as Record<string, string>,
        submitter = (e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
      if (submitter?.name) values[submitter.name] = submitter.value;
      await onSave({
        ...values,
        recipient_users: data.getAll("recipient_users") as string[],
      });
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="modal-backdrop">
      <section className="form-dialog" role="dialog">
        <header>
          <h2>{item ? "编辑工作汇报" : "新增工作汇报"}</h2>
          <button className="icon-button" title="关闭" onClick={onClose}>
            <X size={18} />
          </button>
        </header>
        <form onSubmit={submit}>
          <div className="form-grid">
            <label className="form-field">
              <span>
                汇报标题 <b>*</b>
              </span>
              <input name="title" required defaultValue={item?.title} />
            </label>
            <label className="form-field">
              <span>汇报类型</span>
              <select
                name="report_type"
                defaultValue={item?.report_type ?? "weekly"}
              >
                {types.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="form-field">
            <span>
              汇报日期 <b>*</b>
            </span>
            <input
              name="report_date"
              type="date"
              required
              defaultValue={item?.report_date}
            />
          </label>
          {[
            ["summary", "工作总结"],
            ["completed_work", "已完成工作"],
            ["next_work", "下期工作计划"],
            ["problems", "存在问题"],
            ["suggestions", "意见建议"],
          ].map(([name, text], i) => (
            <label className="form-field" key={name}>
              <span>
                {text}
                {i < 3 ? <b> *</b> : null}
              </span>
              <textarea
                name={name}
                required={i < 3}
                rows={3}
                defaultValue={item?.[name as keyof Report] as string}
              />
            </label>
          ))}
          <fieldset className="recipient-field">
            <legend>接收人</legend>
            {users.map((u) => (
              <label key={u.id}>
                <input
                  type="checkbox"
                  name="recipient_users"
                  value={u.id}
                  defaultChecked={item?.recipient_ids?.includes(u.id)}
                />
                {u.name || u.username}
              </label>
            ))}
          </fieldset>
          <footer>
            <button
              type="button"
              className="secondary-command"
              onClick={onClose}
            >
              取消
            </button>
            <button
              type="submit"
              name="draft"
              className="secondary-command"
              disabled={busy}
            >
              保存草稿
            </button>
            <button
              type="submit"
              name="submit"
              value="1"
              className="primary-command"
              disabled={busy}
            >
              提交汇报
            </button>
          </footer>
        </form>
      </section>
    </div>
  );
}
function Detail({ item, onClose }: { item: Report; onClose: () => void }) {
  return (
    <div className="modal-backdrop">
      <section className="form-dialog" role="dialog">
        <header>
          <h2>{item.title}</h2>
          <button className="icon-button" title="关闭" onClick={onClose}>
            <X size={18} />
          </button>
        </header>
        <div className="report-detail">
          <p>{item.summary}</p>
          <h3>已完成工作</h3>
          <p>{item.completed_work}</p>
          <h3>下期工作计划</h3>
          <p>{item.next_work}</p>
        </div>
      </section>
    </div>
  );
}
function label(v: string) {
  return types.find(([x]) => x === v)?.[1] ?? v;
}
