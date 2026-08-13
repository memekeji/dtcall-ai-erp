import { useEffect, useState } from "react";
import { CircleAlert, RefreshCw } from "lucide-react";
import { api, type LegacyResponse } from "../../shared/api/client";

type SummaryRow = { name: string; quantity: number; value: number };
type Summary = { total_items: number; total_quantity: number; total_value: number; by_category: SummaryRow[]; by_warehouse: SummaryRow[] };
type Transaction = { id: number; transaction_type_display: string; transaction_code: string; item_name: string; warehouse_name: string; quantity: number; create_time: string };
type TransactionReport = { total_in: number; total_out: number; transactions: Transaction[] };
type ValuationBatch = { inventory_id: number; item_code: string; item_name: string; warehouse_name: string; location_name: string; batch_number: string; quantity: number; locked_quantity: number; available_quantity: number; unit_cost: number; total_cost: number; expiry_date: string };
type ValuationReport = { total_value: number; batches: ValuationBatch[] };

export function InventoryReportsConsole() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [transaction, setTransaction] = useState<TransactionReport | null>(null);
  const [valuation, setValuation] = useState<ValuationReport | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const load = async () => {
    setLoading(true); setError("");
    try {
      const [summaryResponse, transactionResponse, valuationResponse] = await Promise.all([
        api<LegacyResponse<Summary>>("/inventory/api/report/summary/"),
        api<LegacyResponse<TransactionReport>>("/inventory/api/report/transaction/"),
        api<LegacyResponse<ValuationReport>>("/inventory/api/report/valuation/"),
      ]);
      if (summaryResponse.code !== 0 || transactionResponse.code !== 0 || valuationResponse.code !== 0) throw new Error(summaryResponse.msg || transactionResponse.msg || valuationResponse.msg || "库存报表加载失败");
      setSummary(summaryResponse.data); setTransaction(transactionResponse.data); setValuation(valuationResponse.data);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "库存报表加载失败"); }
    finally { setLoading(false); }
  };
  useEffect(() => { void load(); }, []);
  return <div className="resource-page">
    <div className="resource-heading"><div><p className="eyebrow">库存分析</p><h1 className="page-title">库存报表</h1></div><button type="button" className="icon-button" title="刷新报表" onClick={() => void load()} disabled={loading}><RefreshCw size={17} /></button></div>
    {error ? <div className="error-state" role="alert"><CircleAlert size={17} />{error}</div> : null}
    <section className="data-frame"><h2>库存汇总报表</h2><div className="summary-strip"><span>库存品项 {summary?.total_items ?? 0}</span><span>库存数量 {summary?.total_quantity ?? 0}</span><span>库存价值 {(summary?.total_value ?? 0).toFixed(2)}</span></div><table><thead><tr><th>物料类别</th><th>数量</th><th>价值</th></tr></thead><tbody>{summary?.by_category?.length ? summary.by_category.map((row) => <tr key={row.name}><td>{row.name || "未分类"}</td><td>{row.quantity}</td><td>{row.value.toFixed(2)}</td></tr>) : <tr><td className="empty-cell" colSpan={3}>暂无类别汇总</td></tr>}</tbody></table><table><thead><tr><th>仓库</th><th>数量</th><th>价值</th></tr></thead><tbody>{summary?.by_warehouse?.length ? summary.by_warehouse.map((row) => <tr key={row.name}><td>{row.name}</td><td>{row.quantity}</td><td>{row.value.toFixed(2)}</td></tr>) : <tr><td className="empty-cell" colSpan={3}>暂无仓库汇总</td></tr>}</tbody></table></section>
    <section className="data-frame"><h2>流水报表</h2><div className="summary-strip"><span>入库量 {transaction?.total_in ?? 0}</span><span>出库量 {transaction?.total_out ?? 0}</span></div><table><thead><tr><th>类型</th><th>单据</th><th>物料</th><th>仓库</th><th>数量</th><th>时间</th></tr></thead><tbody>{transaction?.transactions?.length ? transaction.transactions.map((row) => <tr key={row.id}><td>{row.transaction_type_display}</td><td>{row.transaction_code}</td><td>{row.item_name}</td><td>{row.warehouse_name}</td><td>{row.quantity}</td><td>{row.create_time}</td></tr>) : <tr><td className="empty-cell" colSpan={6}>暂无流水</td></tr>}</tbody></table></section>
    <section className="data-frame"><h2>库存估值报表</h2><div className="summary-strip"><span>批次库存总值 {(valuation?.total_value ?? 0).toFixed(2)}</span><span>在库批次 {valuation?.batches?.length ?? 0}</span></div><table><thead><tr><th>批次</th><th>物料</th><th>仓库/库位</th><th>库存</th><th>可用</th><th>单位成本</th><th>批次成本</th><th>到期日</th></tr></thead><tbody>{valuation?.batches?.length ? valuation.batches.map((row) => <tr key={row.inventory_id}><td>批次 {row.batch_number || "-"}</td><td>{row.item_code} {row.item_name}</td><td>{row.warehouse_name}{row.location_name ? ` / ${row.location_name}` : ""}</td><td>{row.quantity}</td><td>{row.available_quantity}</td><td>{row.unit_cost.toFixed(2)}</td><td>{row.total_cost.toFixed(2)}</td><td>{row.expiry_date || "-"}</td></tr>) : <tr><td className="empty-cell" colSpan={8}>暂无在库批次</td></tr>}</tbody></table></section>
  </div>;
}
