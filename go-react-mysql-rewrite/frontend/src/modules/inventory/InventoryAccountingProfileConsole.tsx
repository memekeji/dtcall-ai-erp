import { useEffect, useState } from "react";
import { CircleAlert, Save } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type Account = { id: number; code: string; name: string };
type Profile = { inventory_account_id: number; purchase_clearing_account_id: number; cost_of_sales_account_id: number; cost_variance_account_id: number; is_active: boolean };
type Payload = { profile: Profile; accounts: Account[] };
const empty: Profile = { inventory_account_id: 0, purchase_clearing_account_id: 0, cost_of_sales_account_id: 0, cost_variance_account_id: 0, is_active: false };

export function InventoryAccountingProfileConsole() {
  const [profile, setProfile] = useState<Profile>(empty);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const load = async () => { try { setError(""); const response = await api<LegacyResponse<Payload>>("/inventory/api/accounting-profile/"); if (response.code !== 0 || !response.data) throw new Error(response.msg || "库存会计配置加载失败"); setProfile(response.data.profile ?? empty); setAccounts(response.data.accounts ?? []); } catch (cause) { setError(cause instanceof Error ? cause.message : "库存会计配置加载失败"); } };
  useEffect(() => { void load(); }, []);
  const save = async () => { try { setSaving(true); setError(""); const response = await api<LegacyResponse<null>>("/inventory/api/accounting-profile/", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(profile) }); if (response.code !== 0) throw new Error(response.msg || "库存会计配置保存失败"); await load(); } catch (cause) { setError(cause instanceof Error ? cause.message : "库存会计配置保存失败"); } finally { setSaving(false); } };
  const select = (field: "inventory_account_id" | "purchase_clearing_account_id" | "cost_of_sales_account_id" | "cost_variance_account_id", label: string) => <label className="form-field"><span>{label}</span><select aria-label={label} value={profile[field] || ""} onChange={(event) => setProfile((value) => ({ ...value, [field]: Number(event.target.value) }))}><option value="">请选择会计科目</option>{accounts.map((account) => <option key={account.id} value={account.id}>{account.code} - {account.name}</option>)}</select></label>;
  return <div className="resource-page"><div className="resource-heading"><div><p className="eyebrow">库存核算</p><h1 className="page-title">库存会计配置</h1></div><button type="button" className="primary-command" onClick={() => void save()} disabled={saving}><Save size={16} />{saving ? "保存中..." : "保存配置"}</button></div>{error ? <div className="error-state" role="alert"><CircleAlert size={17} />{error}</div> : null}<section className="data-frame"><h2>自动凭证科目映射</h2><p className="form-help">启用后，库存入出库及成本调整按映射生成总账草稿凭证。</p><div className="form-grid">{select("inventory_account_id", "存货科目")}{select("purchase_clearing_account_id", "采购暂估科目")}{select("cost_of_sales_account_id", "主营业务成本科目")}{select("cost_variance_account_id", "存货成本差异科目")}</div><label className="checkbox-field"><input aria-label="启用自动凭证" type="checkbox" checked={profile.is_active} onChange={(event) => setProfile((value) => ({ ...value, is_active: event.target.checked }))} /><span>启用自动凭证</span></label></section></div>;
}
