import { useEffect, useState } from "react";
import { AppShell, type AppPage } from "../shared/layout/AppShell";
import { Dashboard } from "../modules/home/Dashboard";
import { AdminConsole } from "../modules/admin/AdminConsole";
import { StorageConsole } from "../modules/storage/StorageConsole";
import { ServiceConfigConsole } from "../modules/service/ServiceConfigConsole";
import { BackupConsole } from "../modules/system/BackupConsole";
import { DiskConsole } from "../modules/storage/DiskConsole";
import { EnterpriseConsole } from "../modules/enterprise/EnterpriseConsole";
import { PersonalNotesConsole } from "../modules/personal/PersonalNotesConsole";
import { PersonalTasksConsole } from "../modules/personal/PersonalTasksConsole";
import { PersonalContactsConsole } from "../modules/personal/PersonalContactsConsole";
import { WorkRecordsConsole } from "../modules/personal/WorkRecordsConsole";
import { WorkReportsConsole } from "../modules/personal/WorkReportsConsole";
import { PersonalNoticesConsole } from "../modules/personal/PersonalNoticesConsole";
import { MeetingMinutesConsole } from "../modules/personal/MeetingMinutesConsole";
import { PersonalDashboardConsole } from "../modules/personal/PersonalDashboardConsole";
import { WorkCalendarConsole } from "../modules/personal/WorkCalendarConsole";
import { MessageConsole } from "../modules/message/MessageConsole";
import { TaskConsole } from "../modules/task/TaskConsole";
import { CustomerSourcesConsole } from "../modules/customer/CustomerSourcesConsole";
import { CustomerGradesConsole } from "../modules/customer/CustomerGradesConsole";
import { CustomerIntentsConsole } from "../modules/customer/CustomerIntentsConsole";
import { CustomersConsole } from "../modules/customer/CustomersConsole";
import { CrmLeadsConsole } from "../modules/customer/CrmLeadsConsole";
import { CrmInteractionsConsole } from "../modules/customer/CrmInteractionsConsole";
import { CommercialConsole } from "../modules/crm/CommercialConsole";
import { OASchedulesConsole } from "../modules/oa/OASchedulesConsole";
import { MeetingsConsole } from "../modules/oa/MeetingsConsole";
import { InventoryCategoriesConsole } from "../modules/inventory/InventoryCategoriesConsole";
import { InventoryWarehousesConsole } from "../modules/inventory/InventoryWarehousesConsole";
import { ApprovalTypesConsole } from "../modules/approval/ApprovalTypesConsole";
import { ApprovalFlowsConsole } from "../modules/approval/ApprovalFlowsConsole";
import { ApprovalRequestsConsole } from "../modules/approval/ApprovalRequestsConsole";
import { ApprovalPendingConsole } from "../modules/approval/ApprovalPendingConsole";
import { SuppliersConsole } from "../modules/contract/SuppliersConsole";
import { PurchaseContractsConsole } from "../modules/contract/PurchaseContractsConsole";
import { InventoryLocationsConsole } from "../modules/inventory/InventoryLocationsConsole";
import { InventoryItemsConsole } from "../modules/inventory/InventoryItemsConsole";
import { ExpensesConsole } from "../modules/finance/ExpensesConsole";
import { FinanceConsole } from "../modules/finance/FinanceConsole";
import { InvoiceRequestsConsole } from "../modules/finance/InvoiceRequestsConsole";
import { PayrollConsole } from "../modules/payroll/PayrollConsole";
import { SupplyForecastConsole } from "../modules/supplychain/SupplyForecastConsole";
import { MarketingConsole } from "../modules/marketing/MarketingConsole";
import { SpiderConsole } from "../modules/spider/SpiderConsole";
import { HRBPConsole } from "../modules/hrbp/HRBPConsole";
import { SupplyChainCoreConsole } from "../modules/supplychain/SupplyChainCoreConsole";
import { AIConsole } from "../modules/ai/AIConsole";
import { InventoryStockOutsConsole } from "../modules/inventory/InventoryStockOutsConsole";
import { InventoryStockInsConsole } from "../modules/inventory/InventoryStockInsConsole";
import { InventoryTransfersConsole } from "../modules/inventory/InventoryTransfersConsole";
import { InventoryStockChecksConsole } from "../modules/inventory/InventoryStockChecksConsole";
import { InventoryPurchasesConsole } from "../modules/inventory/InventoryPurchasesConsole";
import { InventoryReportsConsole } from "../modules/inventory/InventoryReportsConsole";
import { InventoryCostAdjustmentsConsole } from "../modules/inventory/InventoryCostAdjustmentsConsole";
import { InventoryAccountingProfileConsole } from "../modules/inventory/InventoryAccountingProfileConsole";
import { InventorySalesConsole } from "../modules/inventory/InventorySalesConsole";
import { InventoryAlertsConsole } from "../modules/inventory/InventoryAlertsConsole";
import { ProductionPlansConsole } from "../modules/production/ProductionPlansConsole";
import { ProductionTasksConsole } from "../modules/production/ProductionTasksConsole";
import { ProductionProceduresConsole } from "../modules/production/ProductionProceduresConsole";
import { ProductionEquipmentConsole } from "../modules/production/ProductionEquipmentConsole";
import { ProductionBOMsConsole } from "../modules/production/ProductionBOMsConsole";
import { ProductionQualityConsole } from "../modules/production/ProductionQualityConsole";
import { ProductionMaterialFlowConsole } from "../modules/production/ProductionMaterialFlowConsole";
import { ProductionProcessRoutesConsole } from "../modules/production/ProductionProcessRoutesConsole";
import { ProductionCompletionConsole } from "../modules/production/ProductionCompletionConsole";
import { ProductReceiptsConsole } from "../modules/production/ProductReceiptsConsole";
import { ProductionStatisticsConsole } from "../modules/production/ProductionStatisticsConsole";
import { ProductionSchedulingConsole } from "../modules/production/ProductionSchedulingConsole";
import { ProductionLineDayPlansConsole } from "../modules/production/ProductionLineDayPlansConsole";
import { ProductionMaterialRequestsConsole } from "../modules/production/ProductionMaterialRequestsConsole";
import { ProductionOrderChangesConsole } from "../modules/production/ProductionOrderChangesConsole";
import { ProductionMaterialConfirmationConsole } from "../modules/production/ProductionMaterialConfirmationConsole";
import { ProductionDataConsole } from "../modules/production/ProductionDataConsole";
import { ProductionDataPipelineConsole } from "../modules/productiondatapipeline/ProductionDataPipelineConsole";
import { ProductionEquipmentMonitorConsole } from "../modules/production/ProductionEquipmentMonitorConsole";

export function App() {
  const [page, setPage] = useState<AppPage>(() => (window.location.hash.slice(1) as AppPage) || "home");

  useEffect(() => {
    const onHashChange = () => setPage((window.location.hash.slice(1) as AppPage) || "home");
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  return (
    <AppShell page={page} onNavigate={(next) => { window.location.hash = next; }}>
      {page === "ai" ? <AIConsole /> : page === "production-process-routes" ? <ProductionProcessRoutesConsole /> : page === "production-completion" ? <ProductionCompletionConsole /> : page === "production-product-receipts" ? <ProductReceiptsConsole /> : page === "production-statistics" ? <ProductionStatisticsConsole /> : page === "production-scheduling" ? <ProductionSchedulingConsole /> : page === "production-line-day-plans" ? <ProductionLineDayPlansConsole /> : page === "production-material-requests" ? <ProductionMaterialRequestsConsole /> : page === "production-order-changes" ? <ProductionOrderChangesConsole /> : page === "production-material-confirmations" ? <ProductionMaterialConfirmationConsole /> : page === "production-data" ? <ProductionDataConsole /> : page === "production-data-pipeline" ? <ProductionDataPipelineConsole /> : page === "production-monitoring" ? <ProductionEquipmentMonitorConsole /> : page === "home" ? <Dashboard /> : page === "storage" ? <StorageConsole /> : page === "service-config" ? <ServiceConfigConsole /> : page === "backups" ? <BackupConsole /> : page === "disk" ? <DiskConsole /> : page === "enterprise" ? <EnterpriseConsole /> : page === "personal-dashboard" ? <PersonalDashboardConsole /> : page === "work-calendar" ? <WorkCalendarConsole /> : page === "messages" ? <MessageConsole /> : page === "tasks" ? <TaskConsole /> : page === "production-plans" ? <ProductionPlansConsole /> : page === "production-tasks" ? <ProductionTasksConsole /> : page === "production-procedures" ? <ProductionProceduresConsole /> : page === "production-equipment" ? <ProductionEquipmentConsole /> : page === "production-boms" ? <ProductionBOMsConsole /> : page === "production-quality" ? <ProductionQualityConsole /> : page === "production-material-issue" ? <ProductionMaterialFlowConsole type="issue" /> : page === "production-material-return" ? <ProductionMaterialFlowConsole type="return" /> : page === "production-material-scrap" ? <ProductionMaterialFlowConsole type="scrap" /> : page === "customer-sources" ? <CustomerSourcesConsole /> : page === "customer-grades" ? <CustomerGradesConsole /> : page === "customer-intents" ? <CustomerIntentsConsole /> : page === "customers" ? <CustomersConsole /> : page === "crm-leads" ? <CrmLeadsConsole /> : page === "crm-interactions" ? <CrmInteractionsConsole /> : page === "crm-commercial" ? <CommercialConsole /> : page === "payroll" ? <PayrollConsole /> : page === "supply-forecast" ? <SupplyForecastConsole /> : page === "marketing" ? <MarketingConsole /> : page === "spider" ? <SpiderConsole /> : page === "hrbp" ? <HRBPConsole /> : page === "supply-chain" ? <SupplyChainCoreConsole /> : page === "oa-meetings" ? <MeetingsConsole /> : page === "oa-schedules" ? <OASchedulesConsole /> : page === "inventory-categories" ? <InventoryCategoriesConsole /> : page === "inventory-warehouses" ? <InventoryWarehousesConsole /> : page === "inventory-locations" ? <InventoryLocationsConsole /> : page === "inventory-items" ? <InventoryItemsConsole /> : page === "inventory-stockins" ? <InventoryStockInsConsole /> : page === "inventory-stockouts" ? <InventoryStockOutsConsole /> : page === "inventory-transfers" ? <InventoryTransfersConsole /> : page === "inventory-stockchecks" ? <InventoryStockChecksConsole /> : page === "inventory-purchases" ? <InventoryPurchasesConsole /> : page === "inventory-sales" ? <InventorySalesConsole /> : page === "inventory-alerts" ? <InventoryAlertsConsole /> : page === "inventory-reports" ? <InventoryReportsConsole /> : page === "inventory-cost-adjustments" ? <InventoryCostAdjustmentsConsole /> : page === "inventory-accounting-profile" ? <InventoryAccountingProfileConsole /> : page === "approval-types" ? <ApprovalTypesConsole /> : page === "approval-flows" ? <ApprovalFlowsConsole /> : page === "approval-requests" ? <ApprovalRequestsConsole /> : page === "approval-pending" ? <ApprovalPendingConsole /> : page === "purchase-contracts" ? <PurchaseContractsConsole /> : page === "finance" ? <FinanceConsole /> : page === "invoice-requests" ? <InvoiceRequestsConsole /> : page === "expenses" ? <ExpensesConsole /> : page === "suppliers" ? <SuppliersConsole /> : page === "personal-notes" ? <PersonalNotesConsole /> : page === "personal-tasks" ? <PersonalTasksConsole /> : page === "personal-contacts" ? <PersonalContactsConsole /> : page === "work-records" ? <WorkRecordsConsole /> : page === "work-reports" ? <WorkReportsConsole /> : page === "personal-notices" ? <PersonalNoticesConsole mode="notice" /> : page === "company-news" ? <PersonalNoticesConsole mode="news" /> : page === "meeting-minutes" ? <MeetingMinutesConsole /> : <AdminConsole page={page} />}
    </AppShell>
  );
}

