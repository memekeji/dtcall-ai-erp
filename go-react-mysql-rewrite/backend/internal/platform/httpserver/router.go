package httpserver

import (
	"encoding/json"
	"net/http"

	"dtcall-rewrite/backend/internal/modules"
	"dtcall-rewrite/backend/internal/modules/adminoffice"
	"dtcall-rewrite/backend/internal/modules/aicore"
	"dtcall-rewrite/backend/internal/modules/approvalflow"
	"dtcall-rewrite/backend/internal/modules/approvalprocess"
	"dtcall-rewrite/backend/internal/modules/approvalrequest"
	"dtcall-rewrite/backend/internal/modules/approvaltype"
	"dtcall-rewrite/backend/internal/modules/backupcore"
	"dtcall-rewrite/backend/internal/modules/common"
	"dtcall-rewrite/backend/internal/modules/contractcore"
	"dtcall-rewrite/backend/internal/modules/crmcommercial"
	"dtcall-rewrite/backend/internal/modules/crminteraction"
	"dtcall-rewrite/backend/internal/modules/crmleads"
	"dtcall-rewrite/backend/internal/modules/customercore"
	"dtcall-rewrite/backend/internal/modules/customerprofile"
	"dtcall-rewrite/backend/internal/modules/department"
	"dtcall-rewrite/backend/internal/modules/diskcore"
	"dtcall-rewrite/backend/internal/modules/employee"
	"dtcall-rewrite/backend/internal/modules/enterprise"
	"dtcall-rewrite/backend/internal/modules/financecore"
	"dtcall-rewrite/backend/internal/modules/home"
	"dtcall-rewrite/backend/internal/modules/hrbp"
	"dtcall-rewrite/backend/internal/modules/inventoryaccounting"
	"dtcall-rewrite/backend/internal/modules/inventoryalert"
	"dtcall-rewrite/backend/internal/modules/inventorycategory"
	"dtcall-rewrite/backend/internal/modules/inventorycost"
	"dtcall-rewrite/backend/internal/modules/inventoryitem"
	"dtcall-rewrite/backend/internal/modules/inventoryledger"
	"dtcall-rewrite/backend/internal/modules/inventorylocation"
	"dtcall-rewrite/backend/internal/modules/inventorypurchase"
	"dtcall-rewrite/backend/internal/modules/inventorysales"
	"dtcall-rewrite/backend/internal/modules/inventorystockcheck"
	"dtcall-rewrite/backend/internal/modules/inventorystockin"
	"dtcall-rewrite/backend/internal/modules/inventorystockout"
	"dtcall-rewrite/backend/internal/modules/inventorytransfer"
	"dtcall-rewrite/backend/internal/modules/inventorywarehouse"
	"dtcall-rewrite/backend/internal/modules/invoicerequest"
	"dtcall-rewrite/backend/internal/modules/legacyproduction"
	"dtcall-rewrite/backend/internal/modules/marketingcore"
	"dtcall-rewrite/backend/internal/modules/meetingminutes"
	"dtcall-rewrite/backend/internal/modules/menu"
	"dtcall-rewrite/backend/internal/modules/messagecore"
	"dtcall-rewrite/backend/internal/modules/oameeting"
	"dtcall-rewrite/backend/internal/modules/oaschedule"
	"dtcall-rewrite/backend/internal/modules/officeassets"
	"dtcall-rewrite/backend/internal/modules/officecore"
	"dtcall-rewrite/backend/internal/modules/operationlog"
	"dtcall-rewrite/backend/internal/modules/payrollcore"
	"dtcall-rewrite/backend/internal/modules/personalcontact"
	"dtcall-rewrite/backend/internal/modules/personaldashboard"
	"dtcall-rewrite/backend/internal/modules/personalnote"
	"dtcall-rewrite/backend/internal/modules/personalnotice"
	"dtcall-rewrite/backend/internal/modules/personaltask"
	"dtcall-rewrite/backend/internal/modules/position"
	"dtcall-rewrite/backend/internal/modules/productionbom"
	"dtcall-rewrite/backend/internal/modules/productioncompletion"
	"dtcall-rewrite/backend/internal/modules/productiondata"
	"dtcall-rewrite/backend/internal/modules/productiondatapipeline"
	"dtcall-rewrite/backend/internal/modules/productiondayplan"
	"dtcall-rewrite/backend/internal/modules/productionequipment"
	"dtcall-rewrite/backend/internal/modules/productionmaterialconfirmation"
	"dtcall-rewrite/backend/internal/modules/productionmaterialflow"
	"dtcall-rewrite/backend/internal/modules/productionmaterialrequest"
	"dtcall-rewrite/backend/internal/modules/productionorderchange"
	"dtcall-rewrite/backend/internal/modules/productionplan"
	"dtcall-rewrite/backend/internal/modules/productionprocedure"
	"dtcall-rewrite/backend/internal/modules/productionquality"
	"dtcall-rewrite/backend/internal/modules/productionreceipt"
	"dtcall-rewrite/backend/internal/modules/productionroute"
	"dtcall-rewrite/backend/internal/modules/productionscheduling"
	"dtcall-rewrite/backend/internal/modules/productionstatistics"
	"dtcall-rewrite/backend/internal/modules/productiontask"
	"dtcall-rewrite/backend/internal/modules/projectbase"
	"dtcall-rewrite/backend/internal/modules/projectcore"
	"dtcall-rewrite/backend/internal/modules/role"
	"dtcall-rewrite/backend/internal/modules/serviceconfig"
	"dtcall-rewrite/backend/internal/modules/spidercore"
	"dtcall-rewrite/backend/internal/modules/storageconfig"
	"dtcall-rewrite/backend/internal/modules/supplychaincore"
	"dtcall-rewrite/backend/internal/modules/supplyforecast"
	"dtcall-rewrite/backend/internal/modules/systemconfig"
	"dtcall-rewrite/backend/internal/modules/systemtask"
	"dtcall-rewrite/backend/internal/modules/taskcore"
	"dtcall-rewrite/backend/internal/modules/updatecore"
	"dtcall-rewrite/backend/internal/modules/workrecord"
	"dtcall-rewrite/backend/internal/modules/workreport"
)

type RuntimeConfig interface {
	HTTPAddr() string
}

type RouterOption func(*routerOptions)

type routerOptions struct {
	loginSubmitHandler                    http.Handler
	currentUserHandler                    http.Handler
	logoutHandler                         http.Handler
	positionHandler                       *position.Handler
	roleHandler                           *role.Handler
	departmentHandler                     *department.Handler
	employeeHandler                       *employee.Handler
	enterpriseHandler                     *enterprise.Handler
	menuHandler                           *menu.Handler
	operationLogHandler                   *operationlog.Handler
	personalNoteHandler                   *personalnote.Handler
	personalContactHandler                *personalcontact.Handler
	personalTaskHandler                   *personaltask.Handler
	personalNoticeHandler                 *personalnotice.Handler
	meetingMinutesHandler                 *meetingminutes.Handler
	personalDashboardHandler              *personaldashboard.Handler
	messageCoreHandler                    *messagecore.Handler
	taskCoreHandler                       *taskcore.Handler
	projectCoreHandler                    *projectcore.Handler
	projectBaseHandler                    *projectbase.Handler
	aiCoreHandler                         *aicore.Handler
	customerSourceHandler                 *customercore.SourceHandler
	customerGradeHandler                  *customercore.GradeHandler
	customerIntentHandler                 *customercore.IntentHandler
	customerProfileHandler                *customerprofile.Handler
	crmInteractionHandler                 *crminteraction.Handler
	oaScheduleHandler                     *oaschedule.Handler
	oaMeetingHandler                      *oameeting.Handler
	officeHandler                         *officecore.Handler
	adminOfficeHandler                    *adminoffice.Handler
	officeAssetsHandler                   *officeassets.Handler
	inventoryCategoryHandler              *inventorycategory.Handler
	inventoryAccountingHandler            *inventoryaccounting.Handler
	inventoryCostHandler                  *inventorycost.Handler
	inventoryAlertHandler                 *inventoryalert.Handler
	inventoryItemHandler                  *inventoryitem.Handler
	inventoryLedgerHandler                *inventoryledger.Handler
	inventoryStockInHandler               *inventorystockin.Handler
	inventoryStockOutHandler              *inventorystockout.Handler
	inventoryStockCheckHandler            *inventorystockcheck.Handler
	inventoryPurchaseHandler              *inventorypurchase.Handler
	inventorySalesHandler                 *inventorysales.Handler
	inventoryTransferHandler              *inventorytransfer.Handler
	diskHandler                           *diskcore.Handler
	productionTaskHandler                 *productiontask.Handler
	productionPlanHandler                 *productionplan.Handler
	productionEquipmentHandler            *productionequipment.Handler
	productionBOMHandler                  *productionbom.Handler
	productionCompletionHandler           *productioncompletion.Handler
	productionDayPlanHandler              *productiondayplan.Handler
	productionDataHandler                 *productiondata.Handler
	productionDataPipelineHandler         *productiondatapipeline.Handler
	productionProcedureHandler            *productionprocedure.Handler
	productionQualityHandler              *productionquality.Handler
	productionReceiptHandler              *productionreceipt.Handler
	productionRouteHandler                *productionroute.Handler
	productionStatisticsHandler           *productionstatistics.Handler
	productionSchedulingHandler           *productionscheduling.Handler
	productionMaterialFlowHandler         *productionmaterialflow.Handler
	productionMaterialConfirmationHandler *productionmaterialconfirmation.Handler
	productionMaterialRequestHandler      *productionmaterialrequest.Handler
	productionOrderChangeHandler          *productionorderchange.Handler
	legacyProductionHandler               *legacyproduction.Handler
	inventoryWarehouseHandler             *inventorywarehouse.Handler
	approvalTypeHandler                   *approvaltype.Handler
	approvalFlowHandler                   *approvalflow.Handler
	approvalRequestHandler                *approvalrequest.Handler
	approvalProcessHandler                *approvalprocess.Handler
	financeExpenseHandler                 *financecore.Handler
	invoiceRequestHandler                 *invoicerequest.Handler
	payrollHandler                        *payrollcore.Handler
	supplyForecastHandler                 *supplyforecast.Handler
	supplyChainHandler                    *supplychaincore.Handler
	marketingHandler                      *marketingcore.Handler
	spiderHandler                         *spidercore.Handler
	hrbpHandler                           *hrbp.Handler
	contractSupplierHandler               *contractcore.Handler
	crmCommercialHandler                  *crmcommercial.Handler
	crmLeadHandler                        *crmleads.Handler
	inventoryLocationHandler              *inventorylocation.Handler
	homeHandler                           *home.Handler
	commonHandler                         *common.Handler
	systemConfigHandler                   *systemconfig.Handler
	serviceConfigHandler                  *serviceconfig.Handler
	backupHandler                         *backupcore.Handler
	systemTaskHandler                     *systemtask.Handler
	storageConfigHandler                  *storageconfig.Handler
	updateHandler                         *updatecore.Handler
	workRecordHandler                     *workrecord.Handler
	workReportHandler                     *workreport.Handler
}

func WithLoginSubmitHandler(handler http.Handler) RouterOption {
	return func(options *routerOptions) {
		options.loginSubmitHandler = handler
	}
}

func WithCurrentUserHandler(handler http.Handler) RouterOption {
	return func(options *routerOptions) {
		options.currentUserHandler = handler
	}
}

func WithLogoutHandler(handler http.Handler) RouterOption {
	return func(options *routerOptions) {
		options.logoutHandler = handler
	}
}

func WithPositionHandler(handler position.Handler) RouterOption {
	return func(options *routerOptions) {
		options.positionHandler = &handler
	}
}
func WithRoleHandler(handler role.Handler) RouterOption {
	return func(options *routerOptions) { options.roleHandler = &handler }
}
func WithDepartmentHandler(handler department.Handler) RouterOption {
	return func(options *routerOptions) { options.departmentHandler = &handler }
}
func WithEmployeeHandler(handler employee.Handler) RouterOption {
	return func(options *routerOptions) { options.employeeHandler = &handler }
}
func WithEnterpriseHandler(handler enterprise.Handler) RouterOption {
	return func(options *routerOptions) { options.enterpriseHandler = &handler }
}
func WithMenuHandler(handler menu.Handler) RouterOption {
	return func(options *routerOptions) { options.menuHandler = &handler }
}
func WithOperationLogHandler(handler operationlog.Handler) RouterOption {
	return func(options *routerOptions) { options.operationLogHandler = &handler }
}
func WithPersonalNoteHandler(handler personalnote.Handler) RouterOption {
	return func(options *routerOptions) { options.personalNoteHandler = &handler }
}
func WithPersonalContactHandler(handler personalcontact.Handler) RouterOption {
	return func(options *routerOptions) { options.personalContactHandler = &handler }
}
func WithPersonalTaskHandler(handler personaltask.Handler) RouterOption {
	return func(options *routerOptions) { options.personalTaskHandler = &handler }
}
func WithPersonalNoticeHandler(handler personalnotice.Handler) RouterOption {
	return func(options *routerOptions) { options.personalNoticeHandler = &handler }
}
func WithMeetingMinutesHandler(handler meetingminutes.Handler) RouterOption {
	return func(options *routerOptions) { options.meetingMinutesHandler = &handler }
}
func WithPersonalDashboardHandler(handler personaldashboard.Handler) RouterOption {
	return func(options *routerOptions) { options.personalDashboardHandler = &handler }
}
func WithMessageCoreHandler(handler messagecore.Handler) RouterOption {
	return func(options *routerOptions) { options.messageCoreHandler = &handler }
}
func WithTaskCoreHandler(handler taskcore.Handler) RouterOption {
	return func(options *routerOptions) { options.taskCoreHandler = &handler }
}
func WithProjectCoreHandler(handler projectcore.Handler) RouterOption {
	return func(options *routerOptions) { options.projectCoreHandler = &handler }
}
func WithProjectBaseHandler(handler projectbase.Handler) RouterOption {
	return func(options *routerOptions) { options.projectBaseHandler = &handler }
}
func WithAICoreHandler(handler aicore.Handler) RouterOption {
	return func(options *routerOptions) { options.aiCoreHandler = &handler }
}
func WithCustomerSourceHandler(handler customercore.SourceHandler) RouterOption {
	return func(options *routerOptions) { options.customerSourceHandler = &handler }
}
func WithCustomerGradeHandler(handler customercore.GradeHandler) RouterOption {
	return func(options *routerOptions) { options.customerGradeHandler = &handler }
}
func WithCustomerIntentHandler(handler customercore.IntentHandler) RouterOption {
	return func(options *routerOptions) { options.customerIntentHandler = &handler }
}
func WithCustomerProfileHandler(handler customerprofile.Handler) RouterOption {
	return func(options *routerOptions) { options.customerProfileHandler = &handler }
}
func WithCRMInteractionHandler(handler crminteraction.Handler) RouterOption {
	return func(options *routerOptions) { options.crmInteractionHandler = &handler }
}
func WithOAScheduleHandler(handler oaschedule.Handler) RouterOption {
	return func(options *routerOptions) { options.oaScheduleHandler = &handler }
}
func WithOAMeetingHandler(handler oameeting.Handler) RouterOption {
	return func(options *routerOptions) { options.oaMeetingHandler = &handler }
}
func WithOfficeHandler(handler officecore.Handler) RouterOption {
	return func(options *routerOptions) { options.officeHandler = &handler }
}
func WithAdminOfficeHandler(handler adminoffice.Handler) RouterOption {
	return func(options *routerOptions) { options.adminOfficeHandler = &handler }
}
func WithOfficeAssetsHandler(handler officeassets.Handler) RouterOption {
	return func(options *routerOptions) { options.officeAssetsHandler = &handler }
}
func WithInventoryCategoryHandler(handler inventorycategory.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryCategoryHandler = &handler }
}
func WithInventoryAccountingHandler(handler inventoryaccounting.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryAccountingHandler = &handler }
}
func WithInventoryCostHandler(handler inventorycost.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryCostHandler = &handler }
}
func WithInventoryAlertHandler(handler inventoryalert.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryAlertHandler = &handler }
}
func WithInventoryItemHandler(handler inventoryitem.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryItemHandler = &handler }
}
func WithInventoryLedgerHandler(handler inventoryledger.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryLedgerHandler = &handler }
}
func WithInventoryStockInHandler(handler inventorystockin.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryStockInHandler = &handler }
}
func WithInventoryStockOutHandler(handler inventorystockout.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryStockOutHandler = &handler }
}
func WithInventoryTransferHandler(handler inventorytransfer.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryTransferHandler = &handler }
}
func WithInventoryStockCheckHandler(handler inventorystockcheck.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryStockCheckHandler = &handler }
}
func WithInventoryPurchaseHandler(handler inventorypurchase.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryPurchaseHandler = &handler }
}
func WithInventorySalesHandler(handler inventorysales.Handler) RouterOption {
	return func(options *routerOptions) { options.inventorySalesHandler = &handler }
}
func WithDiskHandler(handler diskcore.Handler) RouterOption {
	return func(options *routerOptions) { options.diskHandler = &handler }
}
func WithProductionTaskHandler(handler productiontask.Handler) RouterOption {
	return func(options *routerOptions) { options.productionTaskHandler = &handler }
}
func WithProductionPlanHandler(handler productionplan.Handler) RouterOption {
	return func(options *routerOptions) { options.productionPlanHandler = &handler }
}
func WithProductionEquipmentHandler(handler productionequipment.Handler) RouterOption {
	return func(options *routerOptions) { options.productionEquipmentHandler = &handler }
}
func WithProductionBOMHandler(handler productionbom.Handler) RouterOption {
	return func(options *routerOptions) { options.productionBOMHandler = &handler }
}
func WithProductionCompletionHandler(handler productioncompletion.Handler) RouterOption {
	return func(options *routerOptions) { options.productionCompletionHandler = &handler }
}
func WithProductionDayPlanHandler(handler productiondayplan.Handler) RouterOption {
	return func(options *routerOptions) { options.productionDayPlanHandler = &handler }
}
func WithProductionDataHandler(handler productiondata.Handler) RouterOption {
	return func(options *routerOptions) { options.productionDataHandler = &handler }
}
func WithProductionDataPipelineHandler(handler productiondatapipeline.Handler) RouterOption {
	return func(options *routerOptions) { options.productionDataPipelineHandler = &handler }
}
func WithProductionProcedureHandler(handler productionprocedure.Handler) RouterOption {
	return func(options *routerOptions) { options.productionProcedureHandler = &handler }
}
func WithProductionQualityHandler(handler productionquality.Handler) RouterOption {
	return func(options *routerOptions) { options.productionQualityHandler = &handler }
}
func WithProductionReceiptHandler(handler productionreceipt.Handler) RouterOption {
	return func(options *routerOptions) { options.productionReceiptHandler = &handler }
}
func WithProductionRouteHandler(handler productionroute.Handler) RouterOption {
	return func(options *routerOptions) { options.productionRouteHandler = &handler }
}
func WithProductionStatisticsHandler(handler productionstatistics.Handler) RouterOption {
	return func(options *routerOptions) { options.productionStatisticsHandler = &handler }
}
func WithProductionSchedulingHandler(handler productionscheduling.Handler) RouterOption {
	return func(options *routerOptions) { options.productionSchedulingHandler = &handler }
}
func WithProductionMaterialFlowHandler(handler productionmaterialflow.Handler) RouterOption {
	return func(options *routerOptions) { options.productionMaterialFlowHandler = &handler }
}
func WithProductionMaterialConfirmationHandler(handler productionmaterialconfirmation.Handler) RouterOption {
	return func(options *routerOptions) { options.productionMaterialConfirmationHandler = &handler }
}
func WithProductionMaterialRequestHandler(handler productionmaterialrequest.Handler) RouterOption {
	return func(options *routerOptions) { options.productionMaterialRequestHandler = &handler }
}
func WithProductionOrderChangeHandler(handler productionorderchange.Handler) RouterOption {
	return func(options *routerOptions) { options.productionOrderChangeHandler = &handler }
}
func WithLegacyProductionHandler(handler legacyproduction.Handler) RouterOption {
	return func(options *routerOptions) { options.legacyProductionHandler = &handler }
}
func WithInventoryWarehouseHandler(handler inventorywarehouse.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryWarehouseHandler = &handler }
}
func WithApprovalTypeHandler(handler approvaltype.Handler) RouterOption {
	return func(options *routerOptions) { options.approvalTypeHandler = &handler }
}
func WithApprovalFlowHandler(handler approvalflow.Handler) RouterOption {
	return func(options *routerOptions) { options.approvalFlowHandler = &handler }
}
func WithApprovalRequestHandler(handler approvalrequest.Handler) RouterOption {
	return func(options *routerOptions) { options.approvalRequestHandler = &handler }
}
func WithApprovalProcessHandler(handler approvalprocess.Handler) RouterOption {
	return func(options *routerOptions) { options.approvalProcessHandler = &handler }
}
func WithFinanceExpenseHandler(handler financecore.Handler) RouterOption {
	return func(options *routerOptions) { options.financeExpenseHandler = &handler }
}
func WithInvoiceRequestHandler(handler invoicerequest.Handler) RouterOption {
	return func(options *routerOptions) { options.invoiceRequestHandler = &handler }
}
func WithPayrollHandler(handler payrollcore.Handler) RouterOption {
	return func(options *routerOptions) { options.payrollHandler = &handler }
}
func WithSupplyForecastHandler(handler supplyforecast.Handler) RouterOption {
	return func(options *routerOptions) { options.supplyForecastHandler = &handler }
}
func WithSupplyChainHandler(handler supplychaincore.Handler) RouterOption {
	return func(options *routerOptions) { options.supplyChainHandler = &handler }
}
func WithMarketingHandler(handler marketingcore.Handler) RouterOption {
	return func(options *routerOptions) { options.marketingHandler = &handler }
}
func WithSpiderHandler(handler spidercore.Handler) RouterOption {
	return func(options *routerOptions) { options.spiderHandler = &handler }
}
func WithHRBPHandler(handler hrbp.Handler) RouterOption {
	return func(options *routerOptions) { options.hrbpHandler = &handler }
}
func WithContractSupplierHandler(handler contractcore.Handler) RouterOption {
	return func(options *routerOptions) { options.contractSupplierHandler = &handler }
}
func WithCRMCommercialHandler(handler crmcommercial.Handler) RouterOption {
	return func(options *routerOptions) { options.crmCommercialHandler = &handler }
}
func WithCRMLeadHandler(handler crmleads.Handler) RouterOption {
	return func(options *routerOptions) { options.crmLeadHandler = &handler }
}
func WithInventoryLocationHandler(handler inventorylocation.Handler) RouterOption {
	return func(options *routerOptions) { options.inventoryLocationHandler = &handler }
}
func WithHomeHandler(handler home.Handler) RouterOption {
	return func(options *routerOptions) { options.homeHandler = &handler }
}
func WithCommonHandler(handler common.Handler) RouterOption {
	return func(options *routerOptions) { options.commonHandler = &handler }
}
func WithSystemConfigHandler(handler systemconfig.Handler) RouterOption {
	return func(options *routerOptions) { options.systemConfigHandler = &handler }
}
func WithServiceConfigHandler(handler serviceconfig.Handler) RouterOption {
	return func(options *routerOptions) { options.serviceConfigHandler = &handler }
}
func WithBackupHandler(handler backupcore.Handler) RouterOption {
	return func(options *routerOptions) { options.backupHandler = &handler }
}
func WithSystemTaskHandler(handler systemtask.Handler) RouterOption {
	return func(options *routerOptions) { options.systemTaskHandler = &handler }
}
func WithStorageConfigHandler(handler storageconfig.Handler) RouterOption {
	return func(o *routerOptions) { o.storageConfigHandler = &handler }
}
func WithUpdateHandler(handler updatecore.Handler) RouterOption {
	return func(o *routerOptions) { o.updateHandler = &handler }
}
func WithWorkRecordHandler(handler workrecord.Handler) RouterOption {
	return func(options *routerOptions) { options.workRecordHandler = &handler }
}
func WithWorkReportHandler(handler workreport.Handler) RouterOption {
	return func(options *routerOptions) { options.workReportHandler = &handler }
}

func NewRouter(cfg RuntimeConfig, opts ...RouterOption) http.Handler {
	options := routerOptions{}
	for _, opt := range opts {
		opt(&options)
	}

	mux := http.NewServeMux()

	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
	})

	mux.HandleFunc("GET /readyz", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]string{"status": "ready"})
	})

	mux.HandleFunc("GET /api/version", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, map[string]string{
			"name":     "dtcall-go-react-mysql-rewrite",
			"status":   "bootstrap",
			"httpAddr": cfg.HTTPAddr(),
		})
	})

	mux.HandleFunc("GET /api/modules", func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, http.StatusOK, modules.Manifest())
	})

	if options.loginSubmitHandler != nil {
		mux.Handle("POST /user/login-submit/", options.loginSubmitHandler)
		mux.Handle("GET /user/login-submit/", options.loginSubmitHandler)
	}
	if options.currentUserHandler != nil {
		mux.Handle("GET /api/auth/current-user", options.currentUserHandler)
	}
	if options.logoutHandler != nil {
		mux.Handle("GET /logout/", options.logoutHandler)
		mux.Handle("GET /user/logout/", options.logoutHandler)
	}
	if options.positionHandler != nil {
		options.positionHandler.Register(mux)
	}
	if options.roleHandler != nil {
		options.roleHandler.Register(mux)
	}
	if options.departmentHandler != nil {
		options.departmentHandler.Register(mux)
	}
	if options.employeeHandler != nil {
		options.employeeHandler.Register(mux)
	}
	if options.enterpriseHandler != nil {
		options.enterpriseHandler.Register(mux)
	}
	if options.menuHandler != nil {
		options.menuHandler.Register(mux)
	}
	if options.operationLogHandler != nil {
		options.operationLogHandler.Register(mux)
	}
	if options.personalNoteHandler != nil {
		options.personalNoteHandler.Register(mux)
	}
	if options.personalContactHandler != nil {
		options.personalContactHandler.Register(mux)
	}
	if options.personalTaskHandler != nil {
		options.personalTaskHandler.Register(mux)
	}
	if options.personalNoticeHandler != nil {
		options.personalNoticeHandler.Register(mux)
	}
	if options.meetingMinutesHandler != nil {
		options.meetingMinutesHandler.Register(mux)
	}
	if options.personalDashboardHandler != nil {
		options.personalDashboardHandler.Register(mux)
	}
	if options.messageCoreHandler != nil {
		options.messageCoreHandler.Register(mux)
	}
	if options.taskCoreHandler != nil {
		options.taskCoreHandler.Register(mux)
	}
	if options.projectCoreHandler != nil {
		options.projectCoreHandler.Register(mux)
	}
	if options.projectBaseHandler != nil {
		options.projectBaseHandler.Register(mux)
	}
	if options.aiCoreHandler != nil {
		options.aiCoreHandler.Register(mux)
	}
	if options.customerSourceHandler != nil {
		options.customerSourceHandler.Register(mux)
	}
	if options.customerGradeHandler != nil {
		options.customerGradeHandler.Register(mux)
	}
	if options.customerIntentHandler != nil {
		options.customerIntentHandler.Register(mux)
	}
	if options.customerProfileHandler != nil {
		options.customerProfileHandler.Register(mux)
	}
	if options.crmInteractionHandler != nil {
		options.crmInteractionHandler.Register(mux)
	}
	if options.oaScheduleHandler != nil {
		options.oaScheduleHandler.Register(mux)
	}
	if options.oaMeetingHandler != nil {
		options.oaMeetingHandler.Register(mux)
	}
	if options.officeHandler != nil {
		options.officeHandler.Register(mux)
	}
	if options.adminOfficeHandler != nil {
		options.adminOfficeHandler.Register(mux)
	}
	if options.officeAssetsHandler != nil {
		options.officeAssetsHandler.Register(mux)
	}
	if options.inventoryCategoryHandler != nil {
		options.inventoryCategoryHandler.Register(mux)
	}
	if options.inventoryAccountingHandler != nil {
		options.inventoryAccountingHandler.Register(mux)
	}
	if options.inventoryCostHandler != nil {
		options.inventoryCostHandler.Register(mux)
	}
	if options.inventoryAlertHandler != nil {
		options.inventoryAlertHandler.Register(mux)
	}
	if options.inventoryItemHandler != nil {
		options.inventoryItemHandler.Register(mux)
	}
	if options.inventoryLedgerHandler != nil {
		options.inventoryLedgerHandler.Register(mux)
	}
	if options.inventoryStockInHandler != nil {
		options.inventoryStockInHandler.Register(mux)
	}
	if options.inventoryStockOutHandler != nil {
		options.inventoryStockOutHandler.Register(mux)
	}
	if options.inventoryTransferHandler != nil {
		options.inventoryTransferHandler.Register(mux)
	}
	if options.inventoryStockCheckHandler != nil {
		options.inventoryStockCheckHandler.Register(mux)
	}
	if options.inventoryPurchaseHandler != nil {
		options.inventoryPurchaseHandler.Register(mux)
	}
	if options.inventorySalesHandler != nil {
		options.inventorySalesHandler.Register(mux)
	}
	if options.diskHandler != nil {
		options.diskHandler.Register(mux)
	}
	if options.productionTaskHandler != nil {
		options.productionTaskHandler.Register(mux)
	}
	if options.productionPlanHandler != nil {
		options.productionPlanHandler.Register(mux)
	}
	if options.productionEquipmentHandler != nil {
		options.productionEquipmentHandler.Register(mux)
	}
	if options.productionBOMHandler != nil {
		options.productionBOMHandler.Register(mux)
	}
	if options.productionCompletionHandler != nil {
		options.productionCompletionHandler.Register(mux)
	}
	if options.productionDayPlanHandler != nil {
		options.productionDayPlanHandler.Register(mux)
	}
	if options.productionDataHandler != nil {
		options.productionDataHandler.Register(mux)
	}
	if options.productionDataPipelineHandler != nil {
		options.productionDataPipelineHandler.Register(mux)
	}
	if options.productionProcedureHandler != nil {
		options.productionProcedureHandler.Register(mux)
	}
	if options.productionQualityHandler != nil {
		options.productionQualityHandler.Register(mux)
	}
	if options.productionReceiptHandler != nil {
		options.productionReceiptHandler.Register(mux)
	}
	if options.productionRouteHandler != nil {
		options.productionRouteHandler.Register(mux)
	}
	if options.productionStatisticsHandler != nil {
		options.productionStatisticsHandler.Register(mux)
	}
	if options.productionSchedulingHandler != nil {
		options.productionSchedulingHandler.Register(mux)
	}
	if options.productionMaterialFlowHandler != nil {
		options.productionMaterialFlowHandler.Register(mux)
	}
	if options.productionMaterialConfirmationHandler != nil {
		options.productionMaterialConfirmationHandler.Register(mux)
	}
	if options.productionMaterialRequestHandler != nil {
		options.productionMaterialRequestHandler.Register(mux)
	}
	if options.productionOrderChangeHandler != nil {
		options.productionOrderChangeHandler.Register(mux)
	}
	if options.legacyProductionHandler != nil {
		options.legacyProductionHandler.Register(mux)
	}
	if options.inventoryWarehouseHandler != nil {
		options.inventoryWarehouseHandler.Register(mux)
	}
	if options.approvalTypeHandler != nil {
		options.approvalTypeHandler.Register(mux)
	}
	if options.approvalFlowHandler != nil {
		options.approvalFlowHandler.Register(mux)
	}
	if options.approvalRequestHandler != nil {
		options.approvalRequestHandler.Register(mux)
	}
	if options.approvalProcessHandler != nil {
		options.approvalProcessHandler.Register(mux)
	}
	if options.financeExpenseHandler != nil {
		options.financeExpenseHandler.Register(mux)
	}
	if options.invoiceRequestHandler != nil {
		options.invoiceRequestHandler.Register(mux)
	}
	if options.payrollHandler != nil {
		options.payrollHandler.Register(mux)
	}
	if options.supplyForecastHandler != nil {
		options.supplyForecastHandler.Register(mux)
	}
	if options.supplyChainHandler != nil {
		options.supplyChainHandler.Register(mux)
	}
	if options.marketingHandler != nil {
		options.marketingHandler.Register(mux)
	}
	if options.spiderHandler != nil {
		options.spiderHandler.Register(mux)
	}
	if options.hrbpHandler != nil {
		options.hrbpHandler.Register(mux)
	}
	if options.contractSupplierHandler != nil {
		options.contractSupplierHandler.Register(mux)
	}
	if options.crmCommercialHandler != nil {
		options.crmCommercialHandler.Register(mux)
	}
	if options.crmLeadHandler != nil {
		options.crmLeadHandler.Register(mux)
	}
	if options.inventoryLocationHandler != nil {
		options.inventoryLocationHandler.Register(mux)
	}
	if options.homeHandler != nil {
		options.homeHandler.Register(mux)
	}
	if options.commonHandler != nil {
		options.commonHandler.Register(mux)
	}
	if options.systemConfigHandler != nil {
		options.systemConfigHandler.Register(mux)
	}
	if options.serviceConfigHandler != nil {
		options.serviceConfigHandler.Register(mux)
	}
	if options.backupHandler != nil {
		options.backupHandler.Register(mux)
	}
	if options.systemTaskHandler != nil {
		options.systemTaskHandler.Register(mux)
	}
	if options.storageConfigHandler != nil {
		options.storageConfigHandler.Register(mux)
	}
	if options.updateHandler != nil {
		options.updateHandler.Register(mux)
	}
	if options.workRecordHandler != nil {
		options.workRecordHandler.Register(mux)
	}
	if options.workReportHandler != nil {
		options.workReportHandler.Register(mux)
	}

	return mux
}

func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
