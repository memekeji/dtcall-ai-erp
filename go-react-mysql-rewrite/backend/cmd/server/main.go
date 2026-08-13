package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	"dtcall-rewrite/backend/internal/auth"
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
	"dtcall-rewrite/backend/internal/platform/config"
	"dtcall-rewrite/backend/internal/platform/db"
	"dtcall-rewrite/backend/internal/platform/httpserver"
	_ "github.com/go-sql-driver/mysql"
	"github.com/redis/go-redis/v9"
)

func main() {
	cfg := config.LoadFromEnv()
	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	mysqlDB, err := db.OpenMySQL("mysql", cfg)
	if err != nil {
		logger.Error("failed to initialize mysql handle", "error", err)
		os.Exit(1)
	}
	defer mysqlDB.Close()
	redisClient := redis.NewClient(&redis.Options{
		Addr:     cfg.RedisAddr(),
		Password: cfg.RedisPassword,
		DB:       cfg.RedisDB,
	})
	defer redisClient.Close()

	credentialRepository := auth.NewMySQLCredentialRepositoryFromDB(mysqlDB)
	authService := auth.NewService(credentialRepository)
	captchaVerifier := auth.NewMySQLCaptchaVerifierFromDB(mysqlDB)
	redisStore := auth.NewRedisLoginGuardStore(redisClient)
	loginGuard := auth.NewRedisLoginGuard(redisStore)
	sessionIssuer := auth.NewDjangoRedisSessionIssuer(redisStore, cfg.DjangoSecretKey)
	sessionReader := auth.NewDjangoSessionReader(redisStore, credentialRepository, cfg.DjangoSecretKey)
	auditLogger := auth.NewMySQLLoginAuditLoggerFromDB(mysqlDB)
	permissionRepository := auth.NewMySQLPermissionRepositoryFromDB(mysqlDB)
	dataScopeRepository := auth.NewMySQLDataScopeRepositoryFromDB(mysqlDB)
	menuPermissions, err := auth.LegacyMenuPermissions()
	if err != nil {
		logger.Error("failed to load legacy menu permissions", "error", err)
		os.Exit(1)
	}
	menuRepository := auth.NewMySQLMenuRepositoryFromDB(mysqlDB, menuPermissions)
	positionHandler := position.NewHandler(
		position.NewMySQLStore(mysqlDB),
		position.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
	)
	roleHandler := role.NewHandler(role.NewMySQLStore(mysqlDB), role.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)))
	departmentHandler := department.NewHandler(department.NewMySQLStore(mysqlDB), department.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)))
	employeeHandler := employee.NewHandler(
		employee.NewMySQLStore(mysqlDB),
		employee.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		employee.WithActor(func(ctx context.Context) (int64, bool) {
			session, ok := auth.SessionFromContext(ctx)
			return session.AdminID, ok
		}),
	)
	enterpriseHandler := enterprise.NewHandler(enterprise.NewMySQLStore(mysqlDB), enterprise.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)))
	menuHandler := menu.NewHandler(
		menu.NewMySQLStore(mysqlDB),
		menu.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		menu.WithActor(func(ctx context.Context) (int64, bool) {
			session, ok := auth.SessionFromContext(ctx)
			return session.AdminID, ok
		}),
	)
	operationLogHandler := operationlog.NewHandler(operationlog.NewMySQLStore(mysqlDB), operationlog.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)))
	personalNoteHandler := personalnote.NewHandler(
		personalnote.NewMySQLStore(mysqlDB),
		personalnote.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		personalnote.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	personalContactHandler := personalcontact.NewHandler(
		personalcontact.NewMySQLStore(mysqlDB),
		personalcontact.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		personalcontact.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	personalTaskHandler := personaltask.NewHandler(
		personaltask.NewMySQLStore(mysqlDB),
		personaltask.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		personaltask.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	personalNoticeHandler := personalnotice.NewHandler(
		personalnotice.NewMySQLStore(mysqlDB),
		personalnotice.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		personalnotice.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	meetingMinutesHandler := meetingminutes.NewHandler(
		meetingminutes.NewMySQLStore(mysqlDB),
		meetingminutes.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		meetingminutes.WithPreviewConfig(meetingminutes.PreviewConfig{Enabled: cfg.OnlyOfficeEnabled, PublicPath: cfg.OnlyOfficePublicPath, TokenSecret: cfg.DjangoSecretKey}),
		meetingminutes.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	personalDashboardHandler := personaldashboard.NewHandler(
		personaldashboard.NewMySQLStore(mysqlDB),
		personaldashboard.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	messageCoreHandler := messagecore.NewHandler(
		messagecore.NewMySQLStore(mysqlDB),
		messagecore.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		messagecore.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	taskCoreHandler := taskcore.NewHandler(
		taskcore.NewMySQLStore(mysqlDB),
		taskcore.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		taskcore.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	projectCoreHandler := projectcore.NewHandler(projectcore.NewMySQLStore(mysqlDB), projectcore.WithMediaRoot(cfg.MediaRoot), projectcore.WithOnlyOfficeConfig(projectcore.OnlyOfficeConfig{Enabled: cfg.OnlyOfficeEnabled, PublicPath: cfg.OnlyOfficePublicPath, TokenSecret: cfg.DjangoSecretKey}), projectcore.WithCurrentUser(func(request *http.Request) (int64, bool) {
		session, ok := auth.SessionFromContext(request.Context())
		return session.AdminID, ok
	}), projectcore.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)))
	projectBaseHandler := projectbase.NewHandler(projectbase.NewMySQLStore(mysqlDB))
	aiCoreHandler := aicore.NewHandler(
		aicore.NewMySQLStore(mysqlDB),
		aicore.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
		aicore.WithAuditLogAdministrator(func(request *http.Request) bool {
			session, ok := auth.SessionFromContext(request.Context())
			if !ok {
				return false
			}
			codes, err := permissionRepository.ListCodes(request.Context(), session.AdminID)
			if err != nil {
				return false
			}
			for _, code := range codes {
				if code == "*" {
					return true
				}
			}
			return false
		}),
	)
	customerSourceHandler := customercore.NewSourceHandler(customercore.NewSourceMySQLStore(mysqlDB))
	customerGradeHandler := customercore.NewGradeHandler(customercore.NewGradeMySQLStore(mysqlDB))
	customerIntentHandler := customercore.NewIntentHandler(customercore.NewIntentMySQLStore(mysqlDB))
	customerProfileHandler := customerprofile.NewHandler(
		customerprofile.NewMySQLStore(mysqlDB),
		customerprofile.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	crmInteractionHandler := crminteraction.NewHandler(
		crminteraction.NewMySQLStore(mysqlDB),
		crminteraction.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	oaScheduleHandler := oaschedule.NewHandler(
		oaschedule.NewMySQLStore(mysqlDB),
		oaschedule.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	oaMeetingHandler := oameeting.NewHandler(
		oameeting.NewMySQLStore(mysqlDB),
		oameeting.WithUploadRoot(cfg.MediaRoot),
		oameeting.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	inventoryCategoryHandler := inventorycategory.NewHandler(inventorycategory.NewMySQLStore(mysqlDB))
	inventoryAccountingHandler := inventoryaccounting.NewHandler(inventoryaccounting.NewMySQLStore(mysqlDB))
	inventoryCostHandler := inventorycost.NewHandler(inventorycost.NewMySQLStore(mysqlDB), inventorycost.WithActor(func(r *http.Request) (int64, bool) {
		s, ok := auth.SessionFromContext(r.Context())
		return s.AdminID, ok
	}))
	inventoryAlertHandler := inventoryalert.NewHandler(inventoryalert.NewMySQLStore(mysqlDB))
	inventoryItemHandler := inventoryitem.NewHandler(inventoryitem.NewMySQLStore(mysqlDB))
	inventoryLedgerHandler := inventoryledger.NewHandler(inventoryledger.NewMySQLStore(mysqlDB))
	stockInHandler := inventorystockin.NewHandler(inventorystockin.NewMySQLStore(mysqlDB), inventorystockin.WithActor(func(r *http.Request) (int64, bool) {
		s, ok := auth.SessionFromContext(r.Context())
		return s.AdminID, ok
	}))
	stockOutHandler := inventorystockout.NewHandler(inventorystockout.NewMySQLStore(mysqlDB), inventorystockout.WithActor(func(r *http.Request) (int64, bool) {
		s, ok := auth.SessionFromContext(r.Context())
		return s.AdminID, ok
	}))
	transferHandler := inventorytransfer.NewHandler(inventorytransfer.NewMySQLStore(mysqlDB), inventorytransfer.WithActor(func(r *http.Request) (int64, bool) {
		s, ok := auth.SessionFromContext(r.Context())
		return s.AdminID, ok
	}))
	stockCheckHandler := inventorystockcheck.NewHandler(inventorystockcheck.NewMySQLStore(mysqlDB), inventorystockcheck.WithActor(func(r *http.Request) (int64, bool) {
		s, ok := auth.SessionFromContext(r.Context())
		return s.AdminID, ok
	}))
	purchaseHandler := inventorypurchase.NewHandler(inventorypurchase.NewMySQLStore(mysqlDB))
	salesHandler := inventorysales.NewHandler(inventorysales.NewMySQLStore(mysqlDB))
	diskHandler := diskcore.NewHandler(diskcore.NewMySQLStore(mysqlDB), diskcore.WithCurrentUser(func(r *http.Request) (int64, bool) {
		s, ok := auth.SessionFromContext(r.Context())
		return s.AdminID, ok
	}))
	productionTaskHandler := productiontask.NewHandler(productiontask.NewMySQLStore(mysqlDB), productiontask.WithCurrentUser(func(r *http.Request) (int64, bool) {
		s, ok := auth.SessionFromContext(r.Context())
		return s.AdminID, ok
	}), productiontask.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)))
	productionPlanHandler := productionplan.NewHandler(productionplan.NewMySQLStore(mysqlDB))
	productionEquipmentHandler := productionequipment.NewHandler(productionequipment.NewMySQLStore(mysqlDB), productionequipment.WithCurrentUser(func(r *http.Request) (int64, bool) {
		s, ok := auth.SessionFromContext(r.Context())
		return s.AdminID, ok
	}))
	productionMaterialFlowHandler := productionmaterialflow.NewHandler(productionmaterialflow.NewMySQLStore(mysqlDB))
	productionMaterialConfirmationHandler := productionmaterialconfirmation.NewHandler(productionmaterialconfirmation.NewMySQLStore(mysqlDB))
	productionBOMHandler := productionbom.NewHandler(productionbom.NewMySQLStore(mysqlDB))
	productionCompletionHandler := productioncompletion.NewHandler(productioncompletion.NewMySQLStore(mysqlDB))
	productionDayPlanHandler := productiondayplan.NewHandler(productiondayplan.NewMySQLStore(mysqlDB), productiondayplan.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)), productiondayplan.WithCurrentUser(func(r *http.Request) (int64, bool) {
		s, ok := auth.SessionFromContext(r.Context())
		return s.AdminID, ok
	}))
	productionDataHandler := productiondata.NewHandler(productiondata.NewMySQLStore(mysqlDB))
	productionDataPipelineHandler := productiondatapipeline.NewHandler(productiondatapipeline.NewMySQLStore(mysqlDB))
	productionMaterialRequestHandler := productionmaterialrequest.NewHandler(productionmaterialrequest.NewMySQLStore(mysqlDB))
	productionOrderChangeHandler := productionorderchange.NewHandler(productionorderchange.NewMySQLStore(mysqlDB))
	legacyProductionHandler := legacyproduction.NewHandler()
	productionProcedureHandler := productionprocedure.NewHandler(productionprocedure.NewMySQLStore(mysqlDB))
	productionQualityHandler := productionquality.NewHandler(productionquality.NewMySQLStore(mysqlDB))
	productionReceiptHandler := productionreceipt.NewHandler(productionreceipt.NewMySQLStore(mysqlDB))
	productionRouteHandler := productionroute.NewHandler(productionroute.NewMySQLStore(mysqlDB))
	productionStatisticsHandler := productionstatistics.NewHandler(productionstatistics.NewMySQLStore(mysqlDB))
	productionSchedulingHandler := productionscheduling.NewHandler(productionscheduling.NewMySQLStore(mysqlDB))
	inventoryWarehouseHandler := inventorywarehouse.NewHandler(inventorywarehouse.NewMySQLStore(mysqlDB))
	approvalTypeHandler := approvaltype.NewHandler(approvaltype.NewMySQLStore(mysqlDB))
	approvalFlowHandler := approvalflow.NewHandler(approvalflow.NewMySQLStore(mysqlDB))
	approvalRequestHandler := approvalrequest.NewHandler(
		approvalrequest.NewMySQLStore(mysqlDB),
		approvalrequest.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	approvalProcessHandler := approvalprocess.NewHandler(
		approvalprocess.NewMySQLStore(mysqlDB),
		approvalprocess.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	financeExpenseHandler := financecore.NewHandler(
		financecore.NewMySQLStore(mysqlDB),
		financecore.WithUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	invoiceRequestHandler := invoicerequest.NewHandler(
		invoicerequest.NewMySQLStore(mysqlDB),
		invoicerequest.WithUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	payrollHandler := payrollcore.NewHandler(payrollcore.NewMySQLStore(mysqlDB), payrollcore.WithCurrentUser(func(request *http.Request) (int64, bool) {
		session, ok := auth.SessionFromContext(request.Context())
		return session.AdminID, ok
	}))
	supplyForecastHandler := supplyforecast.NewHandler(supplyforecast.NewMySQLStore(mysqlDB), supplyforecast.WithCurrentUser(func(request *http.Request) (int64, bool) {
		session, ok := auth.SessionFromContext(request.Context())
		return session.AdminID, ok
	}))
	supplyChainHandler := supplychaincore.NewHandler(supplychaincore.NewMySQLStore(mysqlDB), supplychaincore.WithCurrentUser(func(request *http.Request) (int64, bool) {
		session, ok := auth.SessionFromContext(request.Context())
		return session.AdminID, ok
	}))
	marketingHandler := marketingcore.NewHandler(marketingcore.NewMySQLStore(mysqlDB), marketingcore.WithCurrentUser(func(request *http.Request) (int64, bool) {
		session, ok := auth.SessionFromContext(request.Context())
		return session.AdminID, ok
	}))
	spiderHandler := spidercore.NewHandler(spidercore.NewMySQLStore(mysqlDB), spidercore.WithCurrentUser(func(request *http.Request) (int64, bool) {
		session, ok := auth.SessionFromContext(request.Context())
		return session.AdminID, ok
	}))
	hrbpHandler := hrbp.NewHandler(
		hrbp.NewMySQLStore(mysqlDB),
		hrbp.WithUploadRoot(filepath.Join(cfg.MediaRoot, "hrbp")),
		hrbp.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	contractSupplierHandler := contractcore.NewHandler(
		contractcore.NewMySQLStore(mysqlDB),
		contractcore.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	crmCommercialHandler := crmcommercial.NewHandler(crmcommercial.NewMySQLStore(mysqlDB))
	crmLeadHandler := crmleads.NewHandler(
		crmleads.NewMySQLStore(mysqlDB),
		crmleads.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	inventoryLocationHandler := inventorylocation.NewHandler(inventorylocation.NewMySQLStore(mysqlDB))
	workRecordHandler := workrecord.NewHandler(
		workrecord.NewMySQLStore(mysqlDB),
		workrecord.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		workrecord.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	workReportHandler := workreport.NewHandler(
		workreport.NewMySQLStore(mysqlDB),
		workreport.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		workreport.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	homeHandler := home.NewHandler(home.NewMySQLStore(mysqlDB), sessionReader, permissionRepository, menuPermissions)
	commonHandler := common.NewHandler()
	systemConfigHandler := systemconfig.NewHandler(systemconfig.NewMySQLStore(mysqlDB), systemconfig.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)), systemconfig.WithMedia(cfg.MediaRoot, cfg.MediaURL))
	serviceConfigHandler := serviceconfig.NewHandler(serviceconfig.NewMySQLStore(mysqlDB), serviceconfig.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)))
	officeHandler := officecore.NewHandler(
		officecore.NewMySQLStore(mysqlDB),
		officecore.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)),
		officecore.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	adminOfficeHandler := adminoffice.NewHandler(
		adminoffice.NewMySQLStore(mysqlDB),
		adminoffice.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
		adminoffice.WithIsAdmin(func(request *http.Request) bool {
			session, ok := auth.SessionFromContext(request.Context())
			if !ok {
				return false
			}
			scope, err := dataScopeRepository.Get(request.Context(), session.AdminID)
			return err == nil && scope.CanViewAll
		}),
	)
	officeAssetsHandler := officeassets.NewHandler(
		officeassets.NewMySQLStore(mysqlDB),
		officeassets.WithCurrentUser(func(request *http.Request) (int64, bool) {
			session, ok := auth.SessionFromContext(request.Context())
			return session.AdminID, ok
		}),
	)
	backupHandler := backupcore.NewHandler(backupcore.NewMySQLStore(mysqlDB), backupcore.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)), backupcore.WithBackupDir(filepath.Join(cfg.MediaRoot, "backups")))
	systemTaskHandler := systemtask.NewHandler(systemtask.NewMySQLStore(mysqlDB), systemtask.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)))
	storageConfigHandler := storageconfig.NewHandler(storageconfig.NewMySQLStore(mysqlDB), storageconfig.WithAuthorizer(auth.NewPermissionAuthorizer(sessionReader, permissionRepository)))
	updateHandler := updatecore.NewHandler(updatecore.NewRuntimeStore())

	server := &http.Server{
		Addr: cfg.HTTPAddr(),
		Handler: httpserver.NewRouter(cfg, httpserver.WithLoginSubmitHandler(
			auth.NewLoginSubmitHandler(
				authService,
				auth.WithCaptchaVerifier(captchaVerifier),
				auth.WithLoginGuard(loginGuard),
				auth.WithLegacySessionIssuer(sessionIssuer),
				auth.WithLegacySessionCookieSecure(cfg.SessionCookieSecure),
				auth.WithLoginAuditLogger(auditLogger),
			),
		),
			httpserver.WithCurrentUserHandler(auth.NewCurrentUserHandler(
				sessionReader,
				auth.WithCurrentUserPermissions(permissionRepository),
				auth.WithCurrentUserMenus(menuRepository),
				auth.WithCurrentUserDataScope(dataScopeRepository),
			)),
			httpserver.WithLogoutHandler(auth.NewLogoutHandler(sessionReader, auditLogger, cfg.SessionCookieSecure)),
			httpserver.WithPositionHandler(positionHandler),
			httpserver.WithRoleHandler(roleHandler),
			httpserver.WithDepartmentHandler(departmentHandler),
			httpserver.WithEmployeeHandler(employeeHandler),
			httpserver.WithEnterpriseHandler(enterpriseHandler),
			httpserver.WithMenuHandler(menuHandler),
			httpserver.WithOperationLogHandler(operationLogHandler),
			httpserver.WithPersonalNoteHandler(personalNoteHandler),
			httpserver.WithPersonalContactHandler(personalContactHandler),
			httpserver.WithPersonalTaskHandler(personalTaskHandler),
			httpserver.WithPersonalNoticeHandler(personalNoticeHandler),
			httpserver.WithMeetingMinutesHandler(meetingMinutesHandler),
			httpserver.WithPersonalDashboardHandler(personalDashboardHandler),
			httpserver.WithMessageCoreHandler(messageCoreHandler),
			httpserver.WithTaskCoreHandler(taskCoreHandler),
			httpserver.WithProjectCoreHandler(projectCoreHandler),
			httpserver.WithProjectBaseHandler(projectBaseHandler),
			httpserver.WithAICoreHandler(aiCoreHandler),
			httpserver.WithCustomerSourceHandler(customerSourceHandler),
			httpserver.WithCustomerGradeHandler(customerGradeHandler),
			httpserver.WithCustomerIntentHandler(customerIntentHandler),
			httpserver.WithCustomerProfileHandler(customerProfileHandler),
			httpserver.WithCRMInteractionHandler(crmInteractionHandler),
			httpserver.WithOAScheduleHandler(oaScheduleHandler),
			httpserver.WithOAMeetingHandler(oaMeetingHandler),
			httpserver.WithOfficeHandler(officeHandler),
			httpserver.WithAdminOfficeHandler(adminOfficeHandler),
			httpserver.WithOfficeAssetsHandler(officeAssetsHandler),
			httpserver.WithInventoryCategoryHandler(inventoryCategoryHandler),
			httpserver.WithInventoryAccountingHandler(inventoryAccountingHandler),
			httpserver.WithInventoryCostHandler(inventoryCostHandler),
			httpserver.WithInventoryAlertHandler(inventoryAlertHandler),
			httpserver.WithInventoryItemHandler(inventoryItemHandler),
			httpserver.WithInventoryLedgerHandler(inventoryLedgerHandler),
			httpserver.WithInventoryStockInHandler(stockInHandler),
			httpserver.WithInventoryStockOutHandler(stockOutHandler),
			httpserver.WithInventoryTransferHandler(transferHandler),
			httpserver.WithInventoryStockCheckHandler(stockCheckHandler),
			httpserver.WithInventoryPurchaseHandler(purchaseHandler),
			httpserver.WithInventorySalesHandler(salesHandler),
			httpserver.WithDiskHandler(diskHandler),
			httpserver.WithProductionTaskHandler(productionTaskHandler),
			httpserver.WithProductionPlanHandler(productionPlanHandler),
			httpserver.WithProductionEquipmentHandler(productionEquipmentHandler),
			httpserver.WithProductionBOMHandler(productionBOMHandler),
			httpserver.WithProductionCompletionHandler(productionCompletionHandler),
			httpserver.WithProductionDayPlanHandler(productionDayPlanHandler),
			httpserver.WithProductionDataHandler(productionDataHandler),
			httpserver.WithProductionDataPipelineHandler(productionDataPipelineHandler),
			httpserver.WithProductionMaterialRequestHandler(productionMaterialRequestHandler),
			httpserver.WithProductionOrderChangeHandler(productionOrderChangeHandler),
			httpserver.WithLegacyProductionHandler(legacyProductionHandler),
			httpserver.WithProductionProcedureHandler(productionProcedureHandler),
			httpserver.WithProductionQualityHandler(productionQualityHandler),
			httpserver.WithProductionReceiptHandler(productionReceiptHandler),
			httpserver.WithProductionRouteHandler(productionRouteHandler),
			httpserver.WithProductionStatisticsHandler(productionStatisticsHandler),
			httpserver.WithProductionSchedulingHandler(productionSchedulingHandler),
			httpserver.WithProductionMaterialFlowHandler(productionMaterialFlowHandler),
			httpserver.WithProductionMaterialConfirmationHandler(productionMaterialConfirmationHandler),
			httpserver.WithInventoryWarehouseHandler(inventoryWarehouseHandler),
			httpserver.WithApprovalTypeHandler(approvalTypeHandler),
			httpserver.WithApprovalFlowHandler(approvalFlowHandler),
			httpserver.WithApprovalRequestHandler(approvalRequestHandler),
			httpserver.WithApprovalProcessHandler(approvalProcessHandler),
			httpserver.WithFinanceExpenseHandler(financeExpenseHandler),
			httpserver.WithInvoiceRequestHandler(invoiceRequestHandler),
			httpserver.WithPayrollHandler(payrollHandler),
			httpserver.WithSupplyForecastHandler(supplyForecastHandler),
			httpserver.WithSupplyChainHandler(supplyChainHandler),
			httpserver.WithMarketingHandler(marketingHandler),
			httpserver.WithSpiderHandler(spiderHandler),
			httpserver.WithHRBPHandler(hrbpHandler),
			httpserver.WithContractSupplierHandler(contractSupplierHandler),
			httpserver.WithCRMCommercialHandler(crmCommercialHandler),
			httpserver.WithCRMLeadHandler(crmLeadHandler),
			httpserver.WithInventoryLocationHandler(inventoryLocationHandler),
			httpserver.WithWorkRecordHandler(workRecordHandler),
			httpserver.WithWorkReportHandler(workReportHandler),
			httpserver.WithHomeHandler(homeHandler),
			httpserver.WithCommonHandler(commonHandler),
			httpserver.WithSystemConfigHandler(systemConfigHandler),
			httpserver.WithServiceConfigHandler(serviceConfigHandler),
			httpserver.WithBackupHandler(backupHandler),
			httpserver.WithSystemTaskHandler(systemTaskHandler),
			httpserver.WithStorageConfigHandler(storageConfigHandler),
			httpserver.WithUpdateHandler(updateHandler),
		),
		ReadHeaderTimeout: 5 * time.Second,
	}

	go func() {
		logger.Info("starting dtcall rewrite backend", "addr", server.Addr)
		if err := server.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			logger.Error("server failed", "error", err)
			os.Exit(1)
		}
	}()

	stop := make(chan os.Signal, 1)
	signal.Notify(stop, os.Interrupt, syscall.SIGTERM)
	<-stop

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	if err := server.Shutdown(ctx); err != nil {
		logger.Error("server shutdown failed", "error", err)
		os.Exit(1)
	}
	logger.Info("server stopped")
}
