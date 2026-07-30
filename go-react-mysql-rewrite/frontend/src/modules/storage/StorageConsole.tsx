import { useCallback, useEffect, useState } from "react";
import { CircleAlert, HardDrive, Pencil, Plus, Power, RefreshCw, Star, TestTube2, Trash2, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type StorageConfig = {
  id: number;
  name: string;
  storage_type: string;
  is_default: boolean;
  sync_to_local: boolean;
  access_key: string;
  secret_key: string;
  bucket_name: string;
  endpoint: string;
  region: string;
  domain: string;
  base_path: string;
  nas_host: string;
  nas_port: number;
  nas_share_path: string;
  webdav_url: string;
  webdav_username: string;
  webdav_password: string;
  local_path: string;
  max_file_size: number;
  allowed_extensions: string;
  status: string;
  last_error: string;
  description: string;
};

type FormValues = Record<string, string>;
const storageTypes = [
  ["local", "本地存储"], ["aliyun", "阿里云OSS"], ["tencent", "腾讯云COS"], ["huawei", "华为云OBS"], ["baidu", "百度云BOS"], ["qiniu", "七牛云KODO"], ["aws", "AWS S3"], ["feiniu_nas", "飞牛NAS"], ["qunhui_nas", "群晖NAS"], ["webdav", "WebDAV"],
] as const;
const cloudTypes = new Set(["aliyun", "tencent", "huawei", "baidu", "qiniu", "aws"]);
const nasTypes = new Set(["feiniu_nas", "qunhui_nas"]);

export function StorageConsole() {
  const [items, setItems] = useState<StorageConfig[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState<StorageConfig | null | undefined>(undefined);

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

  async function test(path: string, values?: FormValues) {
    setError("");
    try {
      const response = await api<{ status: string; message: string }>(path, values ? { method: "POST", body: new URLSearchParams(values) } : { method: "POST" });
      message(response.message);
      await load();
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "测试失败");
      return false;
    }
  }

  return <div className="resource-page">
    <div className="resource-heading storage-heading">
      <div><p className="eyebrow">系统配置</p><h1 className="page-title">存储配置管理</h1><span className="resource-count">当前 {items.length} 条</span></div>
      <button type="button" className="primary-command" onClick={() => setEditing(null)}><Plus size={16} aria-hidden="true" />新增存储配置</button>
    </div>
    <div className="storage-toolbar"><span>默认配置优先用于上传与文件服务</span><button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button></div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <div className="storage-list">
      {items.length ? items.map((item) => <StorageItem key={item.id} item={item} onEdit={() => setEditing(item)} onAction={mutate} onTest={test} />) : <div className="storage-empty"><HardDrive size={34} aria-hidden="true" /><strong>{loading ? "正在加载..." : "暂无存储配置"}</strong>{!loading ? <button type="button" className="secondary-command" onClick={() => setEditing(null)}>新增存储配置</button> : null}</div>}
    </div>
    {editing !== undefined ? <StorageDialog config={editing} onClose={() => setEditing(undefined)} onSave={async (values) => { const path = editing ? `/system/storage/${editing.id}/` : "/system/storage/add/"; if (await mutate(path, values, editing ? "存储配置已更新" : "存储配置已保存")) setEditing(undefined); }} onTest={(values) => test("/system/storage/test/", values)} /> : null}
  </div>;
}

function StorageItem({ item, onEdit, onAction, onTest }: { item: StorageConfig; onEdit: () => void; onAction: (path: string, values: Record<string, string | number>, success: string) => Promise<boolean>; onTest: (path: string) => Promise<boolean> }) {
  const size = item.max_file_size ? `${Math.round(item.max_file_size / 1024 / 1024)} MB` : "不限制";
  return <article className="storage-item">
    <header><div className="storage-title"><HardDrive size={18} aria-hidden="true" /><strong>{item.name}</strong>{item.is_default ? <span className="default-badge">默认</span> : null}<span className={`storage-status is-${item.status}`}>{item.status === "active" ? "启用" : item.status === "error" ? "错误" : "禁用"}</span></div>
      <div className="table-actions"><button type="button" className="table-icon" title="编辑" onClick={onEdit}><Pencil size={15} /></button><button type="button" className="table-icon" title="测试连接" onClick={() => void onTest(`/system/storage/${item.id}/test/`)}><TestTube2 size={15} /></button>{!item.is_default ? <button type="button" className="table-icon" title="设为默认" onClick={() => void onAction(`/system/storage/${item.id}/set_default/`, {}, "默认存储已更新")}><Star size={15} /></button> : null}<button type="button" className="table-icon" title={item.status === "active" ? "禁用" : "启用"} onClick={() => void onAction(`/system/storage/${item.id}/toggle_status/`, { status: item.status === "active" ? "inactive" : "active" }, "存储状态已更新")}><Power size={15} /></button><button type="button" className="table-icon danger" title="删除" onClick={() => { if (window.confirm(`删除存储配置“${item.name}”？`)) void onAction(`/system/storage/${item.id}/delete/`, {}, "存储配置已删除"); }}><Trash2 size={15} /></button></div>
    </header>
    <dl><div><dt>存储类型</dt><dd>{storageTypeName(item.storage_type)}</dd></div><div><dt>存储位置</dt><dd>{storageLocation(item)}</dd></div><div><dt>最大文件</dt><dd>{size}</dd></div><div><dt>允许扩展名</dt><dd>{item.allowed_extensions || "不限制"}</dd></div></dl>
    {item.last_error ? <p className="storage-error">{item.last_error}</p> : item.description ? <p>{item.description}</p> : null}
  </article>;
}

function StorageDialog({ config, onClose, onSave, onTest }: { config: StorageConfig | null; onClose: () => void; onSave: (values: FormValues) => Promise<void>; onTest: (values: FormValues) => Promise<boolean> }) {
  const [storageType, setStorageType] = useState(config?.storage_type ?? "local");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const cloud = cloudTypes.has(storageType);
  const nas = nasTypes.has(storageType);
  const webdav = storageType === "webdav";
  function values(form: HTMLFormElement) { return Object.fromEntries(new FormData(form).entries()) as FormValues; }
  async function submit(event: React.FormEvent<HTMLFormElement>) { event.preventDefault(); setSaving(true); try { await onSave(values(event.currentTarget)); } finally { setSaving(false); } }
  return <div className="modal-backdrop" role="presentation"><section className="form-dialog storage-dialog" role="dialog" aria-modal="true" aria-labelledby="storage-dialog-title">
    <header><div><p className="eyebrow">文件服务</p><h2 id="storage-dialog-title">{config ? "编辑存储配置" : "新增存储配置"}</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} /></button></header>
    <form onSubmit={submit}><div className="form-grid"><Field name="name" label="配置名称" required defaultValue={config?.name} /><SelectField label="存储类型" required name="storage_type" value={storageType} onChange={setStorageType}>{storageTypes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</SelectField></div>
      {cloud ? <CloudFields config={config} /> : null}{nas ? <NASFields config={config} /> : null}{webdav ? <WebDAVFields config={config} /> : null}{storageType === "local" ? <Field name="local_path" label="本地存储路径" placeholder="media/uploads" defaultValue={config?.local_path} /> : null}
      <div className="form-grid"><Field name="max_file_size" label="最大文件大小 (MB)" type="number" placeholder="0 表示不限制" defaultValue={config?.max_file_size ? String(Math.round(config.max_file_size / 1024 / 1024)) : undefined} /><Field name="allowed_extensions" label="允许的扩展名" placeholder="jpg,png,pdf,docx" defaultValue={config?.allowed_extensions} /></div>
      <label className="check-field"><input type="checkbox" name="is_default" defaultChecked={config?.is_default} />设为默认存储</label><label className="check-field"><input type="checkbox" name="sync_to_local" defaultChecked={config?.sync_to_local} />同步到本地</label><label className="form-field"><span>描述</span><textarea name="description" rows={3} defaultValue={config?.description} /></label>
      <footer><button type="button" className="secondary-command" disabled={testing} onClick={async (event) => { const form = event.currentTarget.form; if (!form) return; setTesting(true); try { await onTest(values(form)); } finally { setTesting(false); } }}>{testing ? "测试中..." : "测试连接"}</button><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer>
    </form>
  </section></div>;
}

function CloudFields({ config }: { config: StorageConfig | null }) { return <div className="form-grid storage-provider-fields"><Field name="access_key" label="AccessKey" required defaultValue={config?.access_key} /><Field name="secret_key" label="SecretKey" required type="password" defaultValue={config?.secret_key} /><Field name="bucket_name" label="存储桶名称" required defaultValue={config?.bucket_name} /><Field name="region" label="区域 (Region)" defaultValue={config?.region} /><Field name="endpoint" label="Endpoint 地址" defaultValue={config?.endpoint} /><Field name="domain" label="访问域名" defaultValue={config?.domain} /><Field name="base_path" label="基础路径" defaultValue={config?.base_path} /></div>; }
function NASFields({ config }: { config: StorageConfig | null }) { return <div className="form-grid storage-provider-fields"><Field name="nas_host" label="NAS 主机地址" required defaultValue={config?.nas_host} /><Field name="nas_port" label="NAS 端口" type="number" defaultValue={config?.nas_port ? String(config.nas_port) : undefined} /><Field name="nas_share_path" label="共享路径" required defaultValue={config?.nas_share_path} /></div>; }
function WebDAVFields({ config }: { config: StorageConfig | null }) { return <div className="form-grid storage-provider-fields"><Field name="webdav_url" label="WebDAV 地址" required defaultValue={config?.webdav_url} /><Field name="webdav_username" label="WebDAV 用户名" defaultValue={config?.webdav_username} /><Field name="webdav_password" label="WebDAV 密码" type="password" defaultValue={config?.webdav_password} /><Field name="base_path" label="基础路径" defaultValue={config?.base_path} /></div>; }
function Field({ name, label, required, type = "text", placeholder, defaultValue }: { name: string; label: string; required?: boolean; type?: string; placeholder?: string; defaultValue?: string }) { return <label className="form-field"><span>{label}{required ? <b> *</b> : null}</span><input name={name} type={type} required={required} placeholder={placeholder} defaultValue={defaultValue} min={type === "number" ? 0 : undefined} /></label>; }
function SelectField({ name, label, required, value, onChange, children }: { name: string; label: string; required?: boolean; value: string; onChange: (value: string) => void; children: React.ReactNode }) { return <label className="form-field"><span>{label}{required ? <b> *</b> : null}</span><select name={name} required={required} value={value} onChange={(event) => onChange(event.target.value)}>{children}</select></label>; }
function storageTypeName(type: string) { return storageTypes.find(([value]) => value === type)?.[1] ?? type; }
function storageLocation(item: StorageConfig) { if (cloudTypes.has(item.storage_type)) return item.bucket_name || "未配置存储桶"; if (nasTypes.has(item.storage_type)) return item.nas_share_path || item.nas_host || "未配置路径"; if (item.storage_type === "webdav") return item.webdav_url || "未配置地址"; return item.local_path || "系统默认路径"; }
