import { useCallback, useEffect, useState } from "react";
import { CircleAlert, HardDrive, Plus, Power, RefreshCw, Star, Trash2, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type StorageConfig = {
  id: number;
  name: string;
  storage_type: string;
  is_default: boolean;
  sync_to_local: boolean;
  local_path: string;
  max_file_size: number;
  allowed_extensions: string;
  status: string;
  description: string;
};

export function StorageConsole() {
  const [items, setItems] = useState<StorageConfig[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [createOpen, setCreateOpen] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await api<LegacyResponse<StorageConfig[]>>("/system/storage/");
      if (response.code !== 0) throw new Error(response.msg ?? "存储配置加载失败");
      setItems(response.data ?? []);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "存储配置加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  function message(text: string) {
    setNotice(text);
    window.setTimeout(() => setNotice(""), 2600);
  }

  async function mutate(path: string, values: Record<string, string | number>, success: string) {
    setError("");
    try {
      const response = await formPost(path, values);
      if (response.code !== 0) throw new Error(response.msg ?? "操作失败");
      message(success);
      await load();
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "操作失败");
      return false;
    }
  }

  return <div className="resource-page">
    <div className="resource-heading storage-heading">
      <div><p className="eyebrow">系统配置</p><h1 className="page-title">存储配置管理</h1><span className="resource-count">当前 {items.length} 条</span></div>
      <button type="button" className="primary-command" onClick={() => setCreateOpen(true)}><Plus size={16} aria-hidden="true" />新增存储配置</button>
    </div>
    <div className="storage-toolbar">
      <span>默认配置优先用于上传与文件服务</span>
      <button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button>
    </div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <div className="storage-list">
      {items.length ? items.map((item) => <StorageItem key={item.id} item={item} onAction={mutate} />) : <div className="storage-empty"><HardDrive size={34} aria-hidden="true" /><strong>{loading ? "正在加载..." : "暂无存储配置"}</strong>{!loading ? <button type="button" className="secondary-command" onClick={() => setCreateOpen(true)}>新增存储配置</button> : null}</div>}
    </div>
    {createOpen ? <CreateStorageDialog onClose={() => setCreateOpen(false)} onCreated={async (values) => { if (await mutate("/system/storage/add/", values, "存储配置已保存")) setCreateOpen(false); }} onTest={async () => { try { const response = await api<{ status: string; message: string }>("/system/storage/test/", { method: "POST", body: new URLSearchParams({ storage_type: "local" }) }); message(response.message); return true; } catch (cause) { setError(cause instanceof Error ? cause.message : "测试失败"); return false; } }} /> : null}
  </div>;
}

function StorageItem({ item, onAction }: { item: StorageConfig; onAction: (path: string, values: Record<string, string | number>, success: string) => Promise<boolean> }) {
  const size = item.max_file_size ? `${Math.round(item.max_file_size / 1024 / 1024)} MB` : "不限制";
  return <article className="storage-item">
    <header>
      <div className="storage-title"><HardDrive size={18} aria-hidden="true" /><strong>{item.name}</strong>{item.is_default ? <span className="default-badge">默认</span> : null}<span className={`storage-status is-${item.status}`}>{item.status === "active" ? "启用" : item.status === "error" ? "错误" : "禁用"}</span></div>
      <div className="table-actions">
        {!item.is_default ? <button type="button" className="table-icon" title="设为默认" onClick={() => void onAction(`/system/storage/${item.id}/set_default/`, {}, "默认存储已更新")}><Star size={15} /></button> : null}
        <button type="button" className="table-icon" title={item.status === "active" ? "禁用" : "启用"} onClick={() => void onAction(`/system/storage/${item.id}/toggle_status/`, { status: item.status === "active" ? "inactive" : "active" }, "存储状态已更新")}><Power size={15} /></button>
        <button type="button" className="table-icon danger" title="删除" onClick={() => { if (window.confirm(`删除存储配置“${item.name}”？`)) void onAction(`/system/storage/${item.id}/delete/`, {}, "存储配置已删除"); }}><Trash2 size={15} /></button>
      </div>
    </header>
    <dl><div><dt>存储类型</dt><dd>本地存储</dd></div><div><dt>存储路径</dt><dd>{item.local_path || "系统默认路径"}</dd></div><div><dt>最大文件</dt><dd>{size}</dd></div><div><dt>允许扩展名</dt><dd>{item.allowed_extensions || "不限制"}</dd></div></dl>
    {item.description ? <p>{item.description}</p> : null}
  </article>;
}

function CreateStorageDialog({ onClose, onCreated, onTest }: { onClose: () => void; onCreated: (values: Record<string, string | number>) => Promise<void>; onTest: () => Promise<boolean> }) {
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget).entries()) as Record<string, string>;
    setSaving(true);
    try { await onCreated(values); } finally { setSaving(false); }
  }
  return <div className="modal-backdrop" role="presentation"><section className="form-dialog" role="dialog" aria-modal="true" aria-labelledby="storage-create-title">
    <header><div><p className="eyebrow">本地文件服务</p><h2 id="storage-create-title">新增存储配置</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} /></button></header>
    <form onSubmit={submit}>
      <input type="hidden" name="storage_type" value="local" />
      <div className="form-grid"><Field name="name" label="配置名称" required /><Field name="local_path" label="本地存储路径" placeholder="media/uploads" /><Field name="max_file_size" label="最大文件大小 (MB)" type="number" placeholder="0 表示不限制" /><Field name="allowed_extensions" label="允许的扩展名" placeholder="jpg,png,pdf,docx" /></div>
      <label className="check-field"><input type="checkbox" name="is_default" />设为默认存储</label>
      <label className="check-field"><input type="checkbox" name="sync_to_local" />同步到本地</label>
      <label className="form-field"><span>描述</span><textarea name="description" rows={3} /></label>
      <footer><button type="button" className="secondary-command" disabled={testing} onClick={async () => { setTesting(true); try { await onTest(); } finally { setTesting(false); } }}>{testing ? "测试中..." : "测试连接"}</button><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer>
    </form>
  </section></div>;
}

function Field({ name, label, required, type = "text", placeholder }: { name: string; label: string; required?: boolean; type?: string; placeholder?: string }) {
  return <label className="form-field"><span>{label}{required ? <b> *</b> : null}</span><input name={name} type={type} required={required} placeholder={placeholder} min={type === "number" ? 0 : undefined} /></label>;
}
