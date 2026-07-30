import { useCallback, useEffect, useState, type FormEvent } from "react";
import { CircleAlert, ClipboardList, Clock3, Pencil, Plus, RefreshCw, Search, Trash2, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type View = "task" | "workhour";
type TaskItem = {
  id: number; title: string; description: string; status: number; status_display: string; priority: number; priority_display: string; progress: number;
  project_id: number; project_name: string; assignee_id: number; assignee_name: string; start_date: string; end_date: string; estimated_hours: number; actual_hours: number; is_overdue?: boolean;
};
type WorkHourItem = { id: number; task_id: number; task_title: string; project_name: string; user_id: number; user_name: string; work_date: string; hours: number; description: string; create_time?: string };
type Values = Record<string, string>;

const taskStatuses: Array<[number, string]> = [[1, "未开始"], [2, "进行中"], [3, "已完成"], [4, "已延期"], [5, "已取消"]];
const priorities: Array<[number, string]> = [[1, "低"], [2, "中"], [3, "高"], [4, "紧急"]];

export function TaskConsole() {
  const [view, setView] = useState<View>("task");
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [workHours, setWorkHours] = useState<WorkHourItem[]>([]);
  const [count, setCount] = useState(0);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [taskID, setTaskID] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editingTask, setEditingTask] = useState<TaskItem | null | undefined>(undefined);
  const [editingWorkHour, setEditingWorkHour] = useState<WorkHourItem | null | undefined>(undefined);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      if (view === "task") {
        const params = new URLSearchParams({ keywords: search, status, priority });
        const response = await api<LegacyResponse<TaskItem[]>>(`/task/datalist/?${params}`);
        if (response.code !== 0) throw new Error(response.msg ?? "任务加载失败");
        setTasks(response.data ?? []);
        setCount(response.count ?? 0);
      } else {
        const params = new URLSearchParams({ task_id: taskID, start_date: dateFrom, end_date: dateTo });
        const response = await api<LegacyResponse<WorkHourItem[]>>(`/task/workhour/datalist/?${params}`);
        if (response.code !== 0) throw new Error(response.msg ?? "工时加载失败");
        setWorkHours(response.data ?? []);
        setCount(response.count ?? 0);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "数据加载失败");
    } finally {
      setLoading(false);
    }
  }, [view, search, status, priority, taskID, dateFrom, dateTo]);

  useEffect(() => { void load(); }, [load]);

  function switchView(next: View) {
    setNotice("");
    setView(next);
  }

  async function saveTask(values: Values) {
    try {
      const path = editingTask ? `/task/${editingTask.id}/edit/` : "/task/add/";
      const response = await formPost(path, values);
      if (response.code !== 0) throw new Error(response.msg ?? "任务保存失败");
      setNotice(response.msg ?? (editingTask ? "任务更新成功" : "任务创建成功"));
      setEditingTask(undefined);
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "任务保存失败"); }
  }

  async function removeTask(item: TaskItem) {
    if (!window.confirm(`删除任务“${item.title}”？`)) return;
    try {
      const response = await formPost(`/task/${item.id}/delete/`, {});
      if (response.code !== 0) throw new Error(response.msg ?? "任务删除失败");
      setNotice(response.msg ?? "任务删除成功");
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "任务删除失败"); }
  }

  async function saveWorkHour(values: Values) {
    try {
      const path = editingWorkHour ? `/task/workhour/${editingWorkHour.id}/edit/` : "/task/workhour/add/";
      const response = await formPost(path, values);
      if (response.code !== 0) throw new Error(response.msg ?? "工时保存失败");
      setNotice(response.msg ?? (editingWorkHour ? "工时记录更新成功" : "工时记录创建成功"));
      setEditingWorkHour(undefined);
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "工时保存失败"); }
  }

  async function removeWorkHour(item: WorkHourItem) {
    if (!window.confirm(`删除工时记录“${item.task_title}”？`)) return;
    try {
      const response = await formPost(`/task/workhour/${item.id}/delete/`, {});
      if (response.code !== 0) throw new Error(response.msg ?? "工时删除失败");
      setNotice(response.msg ?? "工时记录删除成功");
      await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "工时删除失败"); }
  }

  return <div className="resource-page">
    <div className="resource-heading">
      <div><p className="eyebrow">项目协作</p><h1 className="page-title">任务管理</h1><span className="resource-count">当前 {count} 条</span></div>
      <button type="button" className="primary-command" onClick={() => view === "task" ? setEditingTask(null) : setEditingWorkHour(null)}><Plus size={16} />{view === "task" ? "新增任务" : "记录工时"}</button>
    </div>
    <div className="tool-row">
      <button type="button" className={view === "task" ? "primary-command" : "secondary-command"} onClick={() => switchView("task")}><ClipboardList size={16} />任务</button>
      <button type="button" className={view === "workhour" ? "primary-command" : "secondary-command"} onClick={() => switchView("workhour")}><Clock3 size={16} />工时记录</button>
      {view === "task" ? <>
        <label className="search-field"><Search size={16} /><input aria-label="搜索任务" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="搜索标题或描述" /></label>
        <label className="status-select"><select aria-label="任务状态" value={status} onChange={(event) => setStatus(event.target.value)}><option value="">全部状态</option>{taskStatuses.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label className="status-select"><select aria-label="优先级" value={priority} onChange={(event) => setPriority(event.target.value)}><option value="">全部优先级</option>{priorities.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      </> : <>
        <label className="status-select"><input aria-label="筛选任务 ID" type="number" min="1" value={taskID} onChange={(event) => setTaskID(event.target.value)} placeholder="任务 ID" /></label>
        <label className="status-select"><input aria-label="开始日期筛选" type="date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} /></label>
        <label className="status-select"><input aria-label="结束日期筛选" type="date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} /></label>
      </>}
      <button type="button" className="icon-button" title="刷新列表" aria-label="刷新列表" onClick={() => void load()}><RefreshCw size={17} /></button>
    </div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    {view === "task" ? <TaskTable items={tasks} loading={loading} onEdit={setEditingTask} onDelete={removeTask} /> : <WorkHourTable items={workHours} loading={loading} onEdit={setEditingWorkHour} onDelete={removeWorkHour} />}
    {editingTask !== undefined ? <TaskDialog item={editingTask} onClose={() => setEditingTask(undefined)} onSave={saveTask} /> : null}
    {editingWorkHour !== undefined ? <WorkHourDialog item={editingWorkHour} onClose={() => setEditingWorkHour(undefined)} onSave={saveWorkHour} /> : null}
  </div>;
}

function TaskTable({ items, loading, onEdit, onDelete }: Readonly<{ items: TaskItem[]; loading: boolean; onEdit: (item: TaskItem) => void; onDelete: (item: TaskItem) => void }>) {
  return <div className="data-frame"><table><thead><tr><th>任务</th><th>项目 / 负责人</th><th>计划</th><th>优先级</th><th>进度</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td><strong>{item.title}</strong><small className="truncate-cell">{item.description || "无任务说明"}</small></td><td>{item.project_name || "无项目"}<small>{item.assignee_name || "未分配"}</small></td><td>{item.start_date} 至 {item.end_date}<small>预估 {item.estimated_hours}h / 实际 {item.actual_hours}h</small></td><td><span className={`task-priority priority-${item.priority}`}>{item.priority_display || priorityLabel(item.priority)}</span></td><td><div className="task-progress"><i style={{ width: `${item.progress}%` }} /><span>{item.progress}%</span></div></td><td>{item.status_display || statusLabel(item.status)}{item.is_overdue ? <small className="form-error">已逾期</small> : null}</td><td className="table-actions"><button type="button" className="table-icon" title="编辑任务" aria-label="编辑任务" onClick={() => onEdit(item)}><Pencil size={15} /></button><button type="button" className="table-icon danger" title="删除任务" aria-label="删除任务" onClick={() => void onDelete(item)}><Trash2 size={15} /></button></td></tr>) : <tr><td className="empty-cell" colSpan={7}>{loading ? "正在加载..." : "暂无任务"}</td></tr>}</tbody></table></div>;
}

function WorkHourTable({ items, loading, onEdit, onDelete }: Readonly<{ items: WorkHourItem[]; loading: boolean; onEdit: (item: WorkHourItem) => void; onDelete: (item: WorkHourItem) => void }>) {
  return <div className="data-frame"><table><thead><tr><th>工作人员</th><th>关联任务</th><th>日期</th><th>工时</th><th>工作内容</th><th aria-label="操作" /></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td>{item.user_name || `用户 ${item.user_id}`}</td><td><strong>{item.task_title}</strong><small>{item.project_name || "无项目"}</small></td><td>{item.work_date}</td><td>{item.hours} 小时</td><td className="truncate-cell">{item.description || "无工作说明"}</td><td className="table-actions"><button type="button" className="table-icon" title="编辑工时" aria-label="编辑工时" onClick={() => onEdit(item)}><Pencil size={15} /></button><button type="button" className="table-icon danger" title="删除工时" aria-label="删除工时" onClick={() => void onDelete(item)}><Trash2 size={15} /></button></td></tr>) : <tr><td className="empty-cell" colSpan={6}>{loading ? "正在加载..." : "暂无工时记录"}</td></tr>}</tbody></table></div>;
}

function TaskDialog({ item, onClose, onSave }: Readonly<{ item: TaskItem | null; onClose: () => void; onSave: (values: Values) => Promise<void> }>) {
  const [saving, setSaving] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); setSaving(true); try { await onSave(Object.fromEntries(new FormData(event.currentTarget).entries()) as Values); } finally { setSaving(false); } }
  return <div className="modal-backdrop"><section className="form-dialog" role="dialog" aria-modal="true" aria-labelledby="task-dialog-title"><header><div><p className="eyebrow">项目协作</p><h2 id="task-dialog-title">{item ? "编辑任务" : "新增任务"}</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} /></button></header><form onSubmit={submit}>
    <label className="form-field"><span>任务标题 <b>*</b></span><input name="title" required autoFocus defaultValue={item?.title} /></label>
    <div className="form-grid"><label className="form-field"><span>项目 ID</span><input name="project_id" type="number" min="1" defaultValue={item?.project_id || ""} /></label><label className="form-field"><span>负责人 ID</span><input name="assignee_id" type="number" min="1" defaultValue={item?.assignee_id || ""} /></label><label className="form-field"><span>开始日期 <b>*</b></span><input name="start_date" type="date" required defaultValue={item?.start_date} /></label><label className="form-field"><span>结束日期 <b>*</b></span><input name="end_date" type="date" required defaultValue={item?.end_date} /></label><label className="form-field"><span>预估工时</span><input name="estimated_hours" type="number" min="0" step="0.5" defaultValue={item?.estimated_hours ?? 0} /></label><label className="form-field"><span>优先级</span><select name="priority" defaultValue={String(item?.priority ?? 2)}>{priorities.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><label className="form-field"><span>任务状态</span><select name="status" defaultValue={String(item?.status ?? 1)}>{taskStatuses.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><label className="form-field"><span>完成进度</span><input name="progress" type="number" min="0" max="100" defaultValue={item?.progress ?? 0} /></label></div>
    <label className="form-field"><span>参与人员 ID</span><input name="participant_ids" defaultValue="" placeholder="多个 ID 以逗号分隔" /></label><label className="form-field"><span>任务描述</span><textarea name="description" rows={4} defaultValue={item?.description} /></label>
    <footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer>
  </form></section></div>;
}

function WorkHourDialog({ item, onClose, onSave }: Readonly<{ item: WorkHourItem | null; onClose: () => void; onSave: (values: Values) => Promise<void> }>) {
  const [saving, setSaving] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); setSaving(true); try { await onSave(Object.fromEntries(new FormData(event.currentTarget).entries()) as Values); } finally { setSaving(false); } }
  return <div className="modal-backdrop"><section className="form-dialog" role="dialog" aria-modal="true" aria-labelledby="workhour-dialog-title"><header><div><p className="eyebrow">项目协作</p><h2 id="workhour-dialog-title">{item ? "编辑工时" : "记录工时"}</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} /></button></header><form onSubmit={submit}>
    <div className="form-grid"><label className="form-field"><span>任务 ID <b>*</b></span><input name="task_id" type="number" min="1" required defaultValue={item?.task_id} /></label><label className="form-field"><span>工作人员 ID</span><input name="user_id" type="number" min="1" defaultValue={item?.user_id || ""} /></label><label className="form-field"><span>工作日期 <b>*</b></span><input name="work_date" type="date" required defaultValue={item?.work_date} /></label><label className="form-field"><span>工作时长（小时） <b>*</b></span><input name="hours" type="number" min="0.01" step="0.25" required defaultValue={item?.hours} /></label></div>
    <label className="form-field"><span>工作内容</span><textarea name="description" rows={4} defaultValue={item?.description} /></label><footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer>
  </form></section></div>;
}

function statusLabel(value: number) { return taskStatuses.find(([key]) => key === value)?.[1] ?? "未知"; }
function priorityLabel(value: number) { return priorities.find(([key]) => key === value)?.[1] ?? "普通"; }
