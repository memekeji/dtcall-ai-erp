package httpserver

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"dtcall-rewrite/backend/internal/modules/adminoffice"
	"dtcall-rewrite/backend/internal/modules/crmleads"
	"dtcall-rewrite/backend/internal/modules/inventoryaccounting"
	"dtcall-rewrite/backend/internal/modules/inventorycost"
	"dtcall-rewrite/backend/internal/modules/inventorystockout"
	"dtcall-rewrite/backend/internal/modules/meetingminutes"
	"dtcall-rewrite/backend/internal/modules/messagecore"
	"dtcall-rewrite/backend/internal/modules/officeassets"
	"dtcall-rewrite/backend/internal/modules/personalcontact"
	"dtcall-rewrite/backend/internal/modules/personaldashboard"
	"dtcall-rewrite/backend/internal/modules/personalnotice"
	"dtcall-rewrite/backend/internal/modules/systemtask"
	"dtcall-rewrite/backend/internal/modules/taskcore"
	"dtcall-rewrite/backend/internal/modules/updatecore"
	"dtcall-rewrite/backend/internal/modules/workrecord"
	"dtcall-rewrite/backend/internal/modules/workreport"
)

type testConfig struct{}

func (testConfig) HTTPAddr() string { return "127.0.0.1:8080" }

func TestHealthEndpoint(t *testing.T) {
	router := NewRouter(testConfig{})
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodGet, "/healthz", nil)

	router.ServeHTTP(response, request)

	if response.Code != http.StatusOK {
		t.Fatalf("expected status 200, got %d", response.Code)
	}
}

func TestRouterMountsLegacyLoginSubmitHandler(t *testing.T) {
	router := NewRouter(
		testConfig{},
		WithLoginSubmitHandler(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.WriteHeader(http.StatusAccepted)
		})),
	)
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/user/login-submit/", nil)

	router.ServeHTTP(response, request)

	if response.Code != http.StatusAccepted {
		t.Fatalf("expected injected login handler to run, got %d", response.Code)
	}
}

func TestRouterMountsCurrentUserAndBothLegacyLogoutPaths(t *testing.T) {
	currentUserHandler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusAccepted)
	})
	logoutHandler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusNoContent)
	})
	router := NewRouter(
		testConfig{},
		WithCurrentUserHandler(currentUserHandler),
		WithLogoutHandler(logoutHandler),
	)

	for _, testCase := range []struct {
		path string
		want int
	}{
		{path: "/api/auth/current-user", want: http.StatusAccepted},
		{path: "/logout/", want: http.StatusNoContent},
		{path: "/user/logout/", want: http.StatusNoContent},
	} {
		response := httptest.NewRecorder()
		request := httptest.NewRequest(http.MethodGet, testCase.path, nil)
		router.ServeHTTP(response, request)
		if response.Code != testCase.want {
			t.Fatalf("expected injected handler for %s, got %d", testCase.path, response.Code)
		}
	}
}

func TestModuleManifestEndpoint(t *testing.T) {
	router := NewRouter(testConfig{})
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodGet, "/api/modules", nil)

	router.ServeHTTP(response, request)

	if response.Code != http.StatusOK {
		t.Fatalf("expected status 200, got %d", response.Code)
	}

	var modules []map[string]any
	if err := json.Unmarshal(response.Body.Bytes(), &modules); err != nil {
		t.Fatalf("invalid json response: %v", err)
	}
	if len(modules) < 20 {
		t.Fatalf("expected migrated module manifest to cover major modules, got %d", len(modules))
	}
}

func TestRouterMountsPersonalContactHandler(t *testing.T) {
	router := NewRouter(
		testConfig{},
		WithPersonalContactHandler(personalcontact.NewHandler(contactStore{}, personalcontact.WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }))),
	)
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/personal/contact/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected personal contact route to be mounted, got %d", response.Code)
	}
}

func TestRouterMountsInventoryStockOutHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithInventoryStockOutHandler(inventorystockout.NewHandler(stockOutStore{})))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/inventory/api/stockout/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected stock-out route to be mounted, got %d", response.Code)
	}
}

type stockOutStore struct{}

func (stockOutStore) List(context.Context, inventorystockout.ListFilter) ([]inventorystockout.Order, error) {
	return []inventorystockout.Order{}, nil
}
func (stockOutStore) Get(context.Context, int64) (inventorystockout.Order, error) {
	return inventorystockout.Order{}, nil
}
func (stockOutStore) Create(context.Context, inventorystockout.Input) (int64, error) { return 0, nil }
func (stockOutStore) Update(context.Context, int64, inventorystockout.Input) error   { return nil }
func (stockOutStore) Check(context.Context, int64, int64) error                      { return nil }
func (stockOutStore) Stock(context.Context, int64, int64) error                      { return nil }
func (stockOutStore) Cancel(context.Context, int64, int64) error                     { return nil }

type contactStore struct{}

func (contactStore) List(_ context.Context, _ int64, _ string) ([]personalcontact.Contact, int, error) {
	return []personalcontact.Contact{}, 0, nil
}
func (contactStore) Create(context.Context, int64, personalcontact.Input) (personalcontact.Contact, error) {
	return personalcontact.Contact{}, nil
}
func (contactStore) Update(context.Context, int64, int64, personalcontact.Input) error { return nil }
func (contactStore) Delete(context.Context, int64, int64) error                        { return nil }

func TestRouterMountsWorkRecordHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithWorkRecordHandler(workrecord.NewHandler(recordStore{}, workrecord.WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }))))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/personal/record/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected work record route to be mounted, got %d", response.Code)
	}
}

type recordStore struct{}

func (recordStore) List(context.Context, int64, workrecord.Filter) ([]workrecord.Record, int, error) {
	return []workrecord.Record{}, 0, nil
}
func (recordStore) Create(context.Context, int64, workrecord.Input) (workrecord.Record, error) {
	return workrecord.Record{}, nil
}
func (recordStore) Update(context.Context, int64, int64, workrecord.Input) error { return nil }
func (recordStore) Delete(context.Context, int64, int64) error                   { return nil }

func TestRouterMountsWorkReportHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithWorkReportHandler(workreport.NewHandler(reportStore{}, workreport.WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }))))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/personal/report/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected work report route to be mounted, got %d", response.Code)
	}
}

type reportStore struct{}

func (reportStore) List(context.Context, int64, workreport.Filter) ([]workreport.Report, int, error) {
	return []workreport.Report{}, 0, nil
}
func (reportStore) Detail(context.Context, int64, int64) (workreport.Report, error) {
	return workreport.Report{}, nil
}
func (reportStore) Create(context.Context, int64, workreport.Input) (workreport.Report, error) {
	return workreport.Report{}, nil
}
func (reportStore) Update(context.Context, int64, int64, workreport.Input) error { return nil }
func (reportStore) Delete(context.Context, int64, int64) error                   { return nil }

func TestRouterMountsPersonalNoticeHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithPersonalNoticeHandler(personalnotice.NewHandler(noticeStore{}, personalnotice.WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }))))
	for _, path := range []string{"/personal/notice/", "/personal/news/"} {
		response := httptest.NewRecorder()
		router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK {
			t.Fatalf("expected personal notice route %s to be mounted, got %d", path, response.Code)
		}
	}
}

type noticeStore struct{}

func (noticeStore) List(context.Context, personalnotice.Filter) ([]personalnotice.Notice, int, error) {
	return []personalnotice.Notice{}, 0, nil
}

func TestRouterMountsMeetingMinutesHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithMeetingMinutesHandler(meetingminutes.NewHandler(minutesStore{}, meetingminutes.WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }))))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/personal/minutes/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected minutes route, got %d", response.Code)
	}
}

func TestRouterMountsPersonalDashboardMessageAndTaskHandlers(t *testing.T) {
	router := NewRouter(
		testConfig{},
		WithPersonalDashboardHandler(personaldashboard.NewHandler(dashboardStore{}, personaldashboard.WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }))),
		WithMessageCoreHandler(messagecore.NewHandler(messageStore{}, messagecore.WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }))),
		WithTaskCoreHandler(taskcore.NewHandler(taskStore{}, taskcore.WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }))),
	)
	for _, path := range []string{"/personal/", "/message/messages/", "/task/datalist/"} {
		response := httptest.NewRecorder()
		router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK {
			t.Fatalf("expected mounted handler for %s, got %d", path, response.Code)
		}
	}
}

type dashboardStore struct{}

func (dashboardStore) Load(context.Context, int64, time.Time) (personaldashboard.Dashboard, error) {
	return personaldashboard.Dashboard{}, nil
}

type messageStore struct{}

func (messageStore) List(context.Context, int64, messagecore.Filter) ([]messagecore.Message, int, error) {
	return []messagecore.Message{}, 0, nil
}
func (messageStore) MarkRead(context.Context, int64, int64) error    { return nil }
func (messageStore) UnreadCount(context.Context, int64) (int, error) { return 0, nil }
func (messageStore) ListConversations(context.Context, int64) ([]messagecore.Conversation, error) {
	return []messagecore.Conversation{}, nil
}

func TestRouterMountsInventoryCostHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithInventoryCostHandler(inventorycost.NewHandler(costStore{})))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/inventory/api/cost-adjustment/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected cost-adjustment route to be mounted, got %d", response.Code)
	}
}

func TestRouterMountsInventoryAccountingHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithInventoryAccountingHandler(inventoryaccounting.NewHandler(accountingStore{})))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/inventory/api/accounting-profile/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected accounting profile route to be mounted, got %d", response.Code)
	}
}

func TestRouterMountsUpdateHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithUpdateHandler(updatecore.NewHandler(updateStore{})))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/system/version/info/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected update info route, got %d", response.Code)
	}
}

func TestRouterMountsSystemTaskHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithSystemTaskHandler(systemtask.NewHandler(systemTaskStore{})))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/system/task/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected system task route to be mounted, got %d", response.Code)
	}
}

func TestRouterMountsAdminOfficeHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithAdminOfficeHandler(adminoffice.NewHandler(adminOfficeStore{}, adminoffice.WithCurrentUser(func(*http.Request) (int64, bool) { return 1, true }))))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/system/admin_office/meeting_room/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected admin-office route to be mounted, got %d", response.Code)
	}
}

func TestRouterMountsOfficeAssetsHandlerWithoutAdminOfficeRouteConflict(t *testing.T) {
	router := NewRouter(testConfig{}, WithOfficeAssetsHandler(officeassets.NewHandler(officeAssetsStore{}, officeassets.WithCurrentUser(func(*http.Request) (int64, bool) { return 1, true }))))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/system/admin_office/asset/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected office-assets route to be mounted, got %d", response.Code)
	}
}

type officeAssetsStore struct{}

func (officeAssetsStore) ListCategories(context.Context, officeassets.ListQuery) (officeassets.Page[officeassets.Category], error) {
	return officeassets.Page[officeassets.Category]{}, nil
}
func (officeAssetsStore) SaveCategory(context.Context, officeassets.Category) (officeassets.Category, error) {
	return officeassets.Category{}, nil
}
func (officeAssetsStore) DeleteCategory(context.Context, int64) error { return nil }
func (officeAssetsStore) ListBrands(context.Context, officeassets.ListQuery) (officeassets.Page[officeassets.Brand], error) {
	return officeassets.Page[officeassets.Brand]{}, nil
}
func (officeAssetsStore) SaveBrand(context.Context, officeassets.Brand) (officeassets.Brand, error) {
	return officeassets.Brand{}, nil
}
func (officeAssetsStore) DeleteBrand(context.Context, int64) error             { return nil }
func (officeAssetsStore) NextAssetNumber(context.Context, int) (string, error) { return "", nil }
func (officeAssetsStore) ListAssets(context.Context) ([]officeassets.Asset, error) {
	return []officeassets.Asset{}, nil
}
func (officeAssetsStore) SaveAsset(context.Context, officeassets.Asset) (officeassets.Asset, error) {
	return officeassets.Asset{}, nil
}
func (officeAssetsStore) DeleteAsset(context.Context, int64) error { return nil }
func (officeAssetsStore) ListRepairs(context.Context) ([]officeassets.Repair, error) {
	return []officeassets.Repair{}, nil
}
func (officeAssetsStore) SaveRepair(context.Context, officeassets.Repair) (officeassets.Repair, error) {
	return officeassets.Repair{}, nil
}
func (officeAssetsStore) CompleteRepair(context.Context, int64) (officeassets.Repair, error) {
	return officeassets.Repair{}, nil
}
func (officeAssetsStore) DeleteRepair(context.Context, int64) error { return nil }
func (officeAssetsStore) ListVehicles(context.Context) ([]officeassets.Vehicle, error) {
	return []officeassets.Vehicle{}, nil
}
func (officeAssetsStore) SaveVehicle(context.Context, officeassets.Vehicle) (officeassets.Vehicle, error) {
	return officeassets.Vehicle{}, nil
}
func (officeAssetsStore) DeleteVehicle(context.Context, int64) error { return nil }
func (officeAssetsStore) ListMaintenance(context.Context) ([]officeassets.VehicleMaintenance, error) {
	return []officeassets.VehicleMaintenance{}, nil
}
func (officeAssetsStore) SaveMaintenance(context.Context, officeassets.VehicleMaintenance) (officeassets.VehicleMaintenance, error) {
	return officeassets.VehicleMaintenance{}, nil
}
func (officeAssetsStore) DeleteMaintenance(context.Context, int64) error { return nil }
func (officeAssetsStore) ListFees(context.Context) ([]officeassets.VehicleFee, error) {
	return []officeassets.VehicleFee{}, nil
}
func (officeAssetsStore) SaveFee(context.Context, officeassets.VehicleFee) (officeassets.VehicleFee, error) {
	return officeassets.VehicleFee{}, nil
}
func (officeAssetsStore) DeleteFee(context.Context, int64) error { return nil }
func (officeAssetsStore) ListOil(context.Context) ([]officeassets.VehicleOil, error) {
	return []officeassets.VehicleOil{}, nil
}
func (officeAssetsStore) SaveOil(context.Context, officeassets.VehicleOil) (officeassets.VehicleOil, error) {
	return officeassets.VehicleOil{}, nil
}
func (officeAssetsStore) DeleteOil(context.Context, int64) error { return nil }

type adminOfficeStore struct{}

func (adminOfficeStore) ListRooms(context.Context) ([]adminoffice.Room, error) {
	return []adminoffice.Room{}, nil
}
func (adminOfficeStore) SaveRoom(context.Context, adminoffice.Room) (adminoffice.Room, error) {
	return adminoffice.Room{}, nil
}
func (adminOfficeStore) DeleteRoom(context.Context, int64) error { return nil }
func (adminOfficeStore) ListReservations(context.Context, int64, bool) ([]adminoffice.Reservation, error) {
	return []adminoffice.Reservation{}, nil
}
func (adminOfficeStore) SaveReservation(context.Context, int64, adminoffice.ReservationInput) (adminoffice.Reservation, error) {
	return adminoffice.Reservation{}, nil
}
func (adminOfficeStore) DeleteReservation(context.Context, int64, int64, bool) error { return nil }
func (adminOfficeStore) DecideReservation(context.Context, int64, int64, string) (adminoffice.Reservation, error) {
	return adminoffice.Reservation{}, nil
}
func (adminOfficeStore) ListSeals(context.Context) ([]adminoffice.Seal, error) {
	return []adminoffice.Seal{}, nil
}
func (adminOfficeStore) SaveSeal(context.Context, adminoffice.Seal) (adminoffice.Seal, error) {
	return adminoffice.Seal{}, nil
}
func (adminOfficeStore) DeleteSeal(context.Context, int64) error { return nil }
func (adminOfficeStore) ListSealApplications(context.Context, int64, bool) ([]adminoffice.SealApplication, error) {
	return []adminoffice.SealApplication{}, nil
}
func (adminOfficeStore) SaveSealApplication(context.Context, int64, adminoffice.SealApplicationInput) (adminoffice.SealApplication, error) {
	return adminoffice.SealApplication{}, nil
}
func (adminOfficeStore) DeleteSealApplication(context.Context, int64, int64, bool) error { return nil }
func (adminOfficeStore) DecideSealApplication(context.Context, int64, int64, string, string) (adminoffice.SealApplication, error) {
	return adminoffice.SealApplication{}, nil
}
func (adminOfficeStore) ListCategories(context.Context) ([]adminoffice.DocumentCategory, error) {
	return []adminoffice.DocumentCategory{}, nil
}
func (adminOfficeStore) SaveCategory(context.Context, adminoffice.DocumentCategory) (adminoffice.DocumentCategory, error) {
	return adminoffice.DocumentCategory{}, nil
}
func (adminOfficeStore) DeleteCategory(context.Context, int64) error { return nil }
func (adminOfficeStore) ListDocuments(context.Context, int64, bool) ([]adminoffice.Document, error) {
	return []adminoffice.Document{}, nil
}
func (adminOfficeStore) GetDocument(context.Context, int64, int64, bool) (adminoffice.Document, error) {
	return adminoffice.Document{}, nil
}
func (adminOfficeStore) SaveDocument(context.Context, int64, adminoffice.DocumentInput) (adminoffice.Document, error) {
	return adminoffice.Document{}, nil
}
func (adminOfficeStore) DeleteDocument(context.Context, int64, int64, bool) error { return nil }
func (adminOfficeStore) DecideDocument(context.Context, int64, int64, string, string) (adminoffice.Document, error) {
	return adminoffice.Document{}, nil
}

type systemTaskStore struct{}

func (systemTaskStore) List(context.Context, systemtask.Query) (systemtask.Page, error) {
	return systemtask.Page{Items: []systemtask.Task{}}, nil
}
func (systemTaskStore) Get(context.Context, int64) (systemtask.Task, error) {
	return systemtask.Task{}, nil
}
func (systemTaskStore) Save(context.Context, systemtask.Task) (systemtask.Task, error) {
	return systemtask.Task{}, nil
}
func (systemTaskStore) Toggle(context.Context, int64) (systemtask.Task, error) {
	return systemtask.Task{}, nil
}
func (systemTaskStore) Trigger(context.Context, int64, time.Time) (systemtask.Run, error) {
	return systemtask.Run{}, nil
}
func (systemTaskStore) ListRuns(context.Context, int64) ([]systemtask.Run, error) {
	return []systemtask.Run{}, nil
}

type updateStore struct{}

func (updateStore) Info(context.Context) (updatecore.Info, error) { return updatecore.Info{}, nil }
func (updateStore) Health(context.Context) (updatecore.Health, error) {
	return updatecore.Health{}, nil
}
func (updateStore) Act(context.Context, string, updatecore.ActionInput) (updatecore.ActionResult, error) {
	return updatecore.ActionResult{Success: true}, nil
}

type accountingStore struct{}

func (accountingStore) Get(context.Context) (inventoryaccounting.Profile, []inventoryaccounting.Account, error) {
	return inventoryaccounting.Profile{}, []inventoryaccounting.Account{}, nil
}
func (accountingStore) Save(context.Context, inventoryaccounting.Input) error { return nil }

func TestRouterMountsCRMLeadHandler(t *testing.T) {
	router := NewRouter(testConfig{}, WithCRMLeadHandler(crmleads.NewHandler(routerLeadStore{}, crmleads.WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }))))
	response := httptest.NewRecorder()
	router.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/customer/crm/leads/data/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("expected CRM lead route to be mounted, got %d", response.Code)
	}
}

type routerLeadStore struct{}

func (routerLeadStore) List(context.Context, int64, crmleads.Filter) ([]crmleads.Lead, int, error) {
	return []crmleads.Lead{}, 0, nil
}
func (routerLeadStore) Get(context.Context, int64, int64) (crmleads.Lead, error) {
	return crmleads.Lead{}, nil
}
func (routerLeadStore) Create(context.Context, int64, crmleads.Input) (crmleads.Lead, error) {
	return crmleads.Lead{}, nil
}
func (routerLeadStore) Update(context.Context, int64, int64, crmleads.Input) (crmleads.Lead, error) {
	return crmleads.Lead{}, nil
}
func (routerLeadStore) Duplicates(context.Context, int64, int64) ([]crmleads.Lead, error) {
	return []crmleads.Lead{}, nil
}
func (routerLeadStore) Assign(context.Context, int64, []int64, int64, int64) ([]crmleads.ActionResult, error) {
	return []crmleads.ActionResult{}, nil
}
func (routerLeadStore) Invalidate(context.Context, int64, []int64, string) ([]crmleads.ActionResult, error) {
	return []crmleads.ActionResult{}, nil
}
func (routerLeadStore) Convert(context.Context, int64, int64) (crmleads.Conversion, error) {
	return crmleads.Conversion{}, nil
}

type costStore struct{}

func (costStore) List(context.Context) ([]inventorycost.Adjustment, error) {
	return []inventorycost.Adjustment{}, nil
}
func (costStore) Create(context.Context, inventorycost.Input, int64) (int64, error) { return 0, nil }
func (costStore) Approve(context.Context, int64, int64) error                       { return nil }
func (messageStore) CreateConversation(context.Context, int64, messagecore.ConversationInput) (messagecore.Conversation, error) {
	return messagecore.Conversation{}, nil
}
func (messageStore) ListConversationMessages(context.Context, int64, int64) ([]messagecore.ConversationMessage, error) {
	return []messagecore.ConversationMessage{}, nil
}
func (messageStore) SendConversationMessage(context.Context, int64, int64, messagecore.ConversationMessageInput) (messagecore.ConversationMessage, error) {
	return messagecore.ConversationMessage{}, nil
}
func (messageStore) MarkConversationRead(context.Context, int64, int64) (int, error) { return 0, nil }

type taskStore struct{}

func (taskStore) ListTasks(context.Context, int64, taskcore.TaskFilter) ([]taskcore.Task, int, error) {
	return []taskcore.Task{}, 0, nil
}
func (taskStore) DetailTask(context.Context, int64, int64) (taskcore.Task, error) {
	return taskcore.Task{}, nil
}
func (taskStore) CreateTask(context.Context, int64, taskcore.TaskInput) (taskcore.Task, error) {
	return taskcore.Task{}, nil
}
func (taskStore) UpdateTask(context.Context, int64, int64, taskcore.TaskInput) error { return nil }
func (taskStore) DeleteTask(context.Context, int64, int64) error                     { return nil }
func (taskStore) ListWorkHours(context.Context, int64, taskcore.WorkHourFilter) ([]taskcore.WorkHour, int, error) {
	return []taskcore.WorkHour{}, 0, nil
}
func (taskStore) CreateWorkHour(context.Context, int64, taskcore.WorkHourInput) (taskcore.WorkHour, error) {
	return taskcore.WorkHour{}, nil
}
func (taskStore) UpdateWorkHour(context.Context, int64, int64, taskcore.WorkHourInput) error {
	return nil
}
func (taskStore) DeleteWorkHour(context.Context, int64, int64) error { return nil }

type minutesStore struct{}

func (minutesStore) List(context.Context, int64, meetingminutes.Filter) ([]meetingminutes.Minute, int, error) {
	return []meetingminutes.Minute{}, 0, nil
}
func (minutesStore) Detail(context.Context, int64, int64) (meetingminutes.Minute, error) {
	return meetingminutes.Minute{}, nil
}
func (minutesStore) Document(context.Context, int64) (meetingminutes.Minute, error) {
	return meetingminutes.Minute{}, nil
}
func (minutesStore) Create(context.Context, int64, meetingminutes.Input) (meetingminutes.Minute, error) {
	return meetingminutes.Minute{}, nil
}
func (minutesStore) Update(context.Context, int64, int64, meetingminutes.Input) error { return nil }
func (minutesStore) Delete(context.Context, int64, int64) error                       { return nil }
