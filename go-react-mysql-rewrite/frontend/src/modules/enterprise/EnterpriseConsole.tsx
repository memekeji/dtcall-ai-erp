import { useCallback, useEffect, useState } from "react";
import { Building2, CircleAlert, Pencil, Plus, RefreshCw, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type Enterprise = {
  id: number;
  title: string;
  city: string;
  bank: string;
  bank_sn: string;
  tax_num: string;
  phone: string;
  address: string;
  remark: string;
  status: number;
};

type EnterpriseValues = Record<string, string>;

export function EnterpriseConsole() {
  const [items, setItems] = useState<Enterprise[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState<Enterprise | null | undefined>(undefined);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const response = await api<LegacyResponse<Enterprise[]>>("/enterprise/enterprise_list/");
      if (response.code !== 0) throw new Error(response.msg ?? "企业数据加载失败");
      setItems(response.data ?? []);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "企业数据加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  function message(text: string) {
    setNotice(text);
    window.setTimeout(() => setNotice(""), 2600);
  }

  async function save(values: EnterpriseValues) {
    setError("");
    try {
      const path = editing ? `/enterprise/enterprise_add/${editing.id}/` : "/enterprise/enterprise_add/";
      const response = await formPost(path, values);
      if (response.code !== 0) throw new Error(response.msg ?? "保存失败");
      message(response.msg ?? "保存成功");
      setEditing(undefined);
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败");
    }
  }

  return <div className="resource-page">
    <div className="resource-heading">
      <div><p className="eyebrow">基础资料</p><h1 className="page-title">企业管理</h1><span className="resource-count">当前 {items.length} 条</span></div>
      <button type="button" className="primary-command" onClick={() => setEditing(null)}><Plus size={16} aria-hidden="true" />新增企业</button>
    </div>
    <div className="enterprise-toolbar"><span>维护开票、银行与企业联系信息</span><button type="button" className="icon-button" title="刷新列表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} aria-hidden="true" /></button></div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} aria-hidden="true" /><span>{error}</span><button type="button" onClick={() => void load()}>重试</button></div> : null}
    <div className="data-frame enterprise-table"><table><thead><tr><th>ID</th><th>企业名称</th><th>所在城市</th><th>开户银行</th><th>纳税人识别号</th><th>状态</th><th aria-label="操作" /></tr></thead><tbody>
      {items.length ? items.map((item) => <tr key={item.id}><td>{item.id}</td><td><strong>{item.title}</strong><small>{item.phone || "未填写联系电话"}</small></td><td>{item.city || "-"}</td><td>{item.bank || "-"}<small>{item.bank_sn || "未填写账号"}</small></td><td>{item.tax_num || "-"}</td><td><StatusBadge status={item.status} /></td><td className="table-actions"><button type="button" className="table-icon" title="编辑企业" onClick={() => setEditing(item)}><Pencil size={15} aria-hidden="true" /></button></td></tr>) : <tr><td className="empty-cell" colSpan={7}>{loading ? "正在加载..." : "暂无企业数据"}</td></tr>}
    </tbody></table></div>
    {editing !== undefined ? <EnterpriseDialog enterprise={editing} onClose={() => setEditing(undefined)} onSave={save} /> : null}
  </div>;
}

function StatusBadge({ status }: { status: number }) {
  if (status === 1) return <span className="status-badge is-active">启用</span>;
  if (status === 0) return <span className="status-badge is-inactive">禁用</span>;
  return <span className="status-badge">已删除</span>;
}

function EnterpriseDialog({ enterprise, onClose, onSave }: { enterprise: Enterprise | null; onClose: () => void; onSave: (values: EnterpriseValues) => Promise<void> }) {
  const [saving, setSaving] = useState(false);
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    try {
      await onSave(Object.fromEntries(new FormData(event.currentTarget).entries()) as EnterpriseValues);
    } finally {
      setSaving(false);
    }
  }
  return <div className="modal-backdrop" role="presentation"><section className="form-dialog enterprise-dialog" role="dialog" aria-modal="true" aria-labelledby="enterprise-dialog-title">
    <header><div><p className="eyebrow">企业资料</p><h2 id="enterprise-dialog-title">{enterprise ? "编辑企业" : "新增企业"}</h2></div><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} aria-hidden="true" /></button></header>
    <form onSubmit={submit}><div className="form-grid"><Field name="title" label="企业名称" required defaultValue={enterprise?.title} /><Field name="city" label="所在城市" defaultValue={enterprise?.city} /><Field name="bank" label="开户银行" defaultValue={enterprise?.bank} /><Field name="bank_sn" label="银行账号" defaultValue={enterprise?.bank_sn} /><Field name="tax_num" label="纳税人识别号" defaultValue={enterprise?.tax_num} /><Field name="phone" label="电话" defaultValue={enterprise?.phone} /></div><Field name="address" label="开票地址" defaultValue={enterprise?.address} /><label className="form-field"><span>状态</span><select name="status" defaultValue={String(enterprise?.status ?? 1)}><option value="1">启用</option><option value="0">禁用</option></select></label><label className="form-field"><span>备注</span><textarea name="remark" rows={4} defaultValue={enterprise?.remark} /></label><footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "保存中..." : "保存"}</button></footer></form>
  </section></div>;
}

function Field({ name, label, required, defaultValue }: { name: string; label: string; required?: boolean; defaultValue?: string }) {
  return <label className="form-field"><span>{label}{required ? <b> *</b> : null}</span><input name={name} required={required} defaultValue={defaultValue} /></label>;
}
