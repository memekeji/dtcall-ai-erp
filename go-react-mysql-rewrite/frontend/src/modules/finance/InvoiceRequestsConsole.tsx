import { useCallback, useEffect, useState } from "react";
import { Check, CircleAlert, FileText, Plus, RefreshCw, X } from "lucide-react";
import { api, formPost, type LegacyResponse } from "../../shared/api/client";

type InvoiceRequest = {
  id: number; order_id: number; order_number: string; customer_name: string; amount: string;
  invoice_type: number; invoice_type_display: string; invoice_title: string; tax_number?: string;
  reason: string; remark?: string; status: string; status_display: string; applicant?: string;
  reviewer?: string; review_comment?: string; invoice_id?: number; create_time?: string;
};

export function InvoiceRequestsConsole() {
  const [items, setItems] = useState<InvoiceRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const response = await api<LegacyResponse<InvoiceRequest[]>>("/finance/invoice-request/datalist/");
      if (response.code !== 0) throw new Error(response.msg ?? "开票申请加载失败");
      setItems(response.data ?? []);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "开票申请加载失败"); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function approve(id: number, action: "approved" | "rejected") {
    try {
      const response = await api<LegacyResponse<InvoiceRequest>>("/finance/invoice-request/approval/", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ request_id: id, action, comment: action === "approved" ? "同意开票" : "驳回申请" }) });
      if (response.code !== 0) throw new Error(response.msg ?? "审批失败");
      setNotice(response.msg ?? "审批成功"); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "审批失败"); }
  }
  async function save(values: Record<string, string>) {
    try {
      const response = await formPost("/finance/invoice-request/add/", values);
      if (response.code !== 0) throw new Error(response.msg ?? "申请失败");
      setCreating(false); setNotice(response.msg ?? "申请成功"); await load();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "申请失败"); }
  }

  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">财务管理</p><h1 className="page-title">开票申请</h1></div><button className="primary-command" type="button" onClick={() => setCreating(true)}><Plus size={16} />新建开票申请</button></div>
    <div className="tool-row"><button type="button" className="icon-button" title="刷新列表" aria-label="刷新列表" onClick={() => void load()}><RefreshCw size={17} /></button></div>
    {notice ? <div className="notice" role="status">{notice}</div> : null}
    {error ? <div className="error-state" role="alert"><CircleAlert size={18} /><span>{error}</span></div> : null}
    <div className="data-frame"><table><thead><tr><th>订单编号</th><th>客户</th><th>金额</th><th>发票类型</th><th>申请人</th><th>状态</th><th>操作</th></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.id}><td><code>{item.order_number || `#${item.order_id}`}</code></td><td>{item.customer_name || "-"}</td><td>{item.amount}</td><td>{item.invoice_type_display}</td><td>{item.applicant || "-"}</td><td>{item.status_display}</td><td>{item.status === "pending" ? <button type="button" className="table-icon" aria-label="批准申请" title="批准申请" onClick={() => void approve(item.id, "approved")}><Check size={15} /></button> : item.invoice_id ? <span>发票 #{item.invoice_id}</span> : "-"}</td></tr>) : <tr><td colSpan={7} className="empty-cell">{loading ? "正在加载..." : "暂无开票申请"}</td></tr>}</tbody></table></div>
    {creating ? <RequestDialog onClose={() => setCreating(false)} onSave={save} /> : null}
  </div>;
}

function RequestDialog({ onClose, onSave }: { onClose: () => void; onSave: (values: Record<string, string>) => Promise<void> }) {
  const [saving, setSaving] = useState(false);
  async function submit(event: React.FormEvent<HTMLFormElement>) { event.preventDefault(); setSaving(true); try { await onSave(Object.fromEntries(new FormData(event.currentTarget).entries()) as Record<string, string>); } finally { setSaving(false); } }
  return <div className="modal-backdrop"><section className="form-dialog" role="dialog" aria-modal="true" aria-label="新建开票申请"><header><h2>新建开票申请</h2><button type="button" className="icon-button" title="关闭" onClick={onClose}><X size={18} /></button></header><form onSubmit={submit}><div className="form-grid"><Field label="关联订单ID" name="order_id" type="number" required /><Field label="开票金额" name="amount" type="number" required /><label className="form-field"><span>发票类型 <b>*</b></span><select name="invoice_type" aria-label="发票类型" defaultValue="2"><option value="1">增值税专用发票</option><option value="2">普通发票</option><option value="3">电子发票</option></select></label><Field label="开票抬头" name="invoice_title" required /><Field label="纳税人识别号" name="tax_number" /><TextArea label="申请理由" name="reason" required /><TextArea label="备注" name="remark" /></div><footer><button type="button" className="secondary-command" onClick={onClose}>取消</button><button type="submit" className="primary-command" disabled={saving}>{saving ? "提交中..." : "提交申请"}</button></footer></form></section></div>;
}
function Field({ label, name, type = "text", required = false }: { label: string; name: string; type?: string; required?: boolean }) { return <label className="form-field"><span>{label} {required ? <b>*</b> : null}</span><input aria-label={label} name={name} type={type} min={type === "number" ? "0.01" : undefined} step={type === "number" ? "0.01" : undefined} required={required} /></label>; }
function TextArea({ label, name, required = false }: { label: string; name: string; required?: boolean }) { return <label className="form-field"><span>{label} {required ? <b>*</b> : null}</span><textarea aria-label={label} name={name} rows={3} required={required} /></label>; }
