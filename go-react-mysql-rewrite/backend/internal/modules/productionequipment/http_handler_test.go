package productionequipment

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type testStore struct{ created Input }

func (s *testStore) List(context.Context) ([]Equipment, error) {
	return []Equipment{{ID: 1, Name: "一号焊接机", Code: "EQ-WELD-01", Status: 1}}, nil
}
func (s *testStore) Create(_ context.Context, value Input) (int64, error) {
	s.created = value
	return 2, nil
}
func (s *testStore) Update(context.Context, int64, Input) error { return nil }
func (s *testStore) Delete(context.Context, int64) error        { return nil }
func (s *testStore) Monitor(context.Context) ([]MonitorStatus, error) {
	return []MonitorStatus{{Equipment: Equipment{ID: 1, Name: "一号焊接机", Code: "EQ-WELD-01", Status: 1}, MonitoringStatus: "active", LatestData: &DataPoint{MetricName: "temperature", MetricValue: "68", MetricUnit: "C"}}}, nil
}
func (s *testStore) Status(context.Context, int64) (MonitorStatus, error) {
	return MonitorStatus{Equipment: Equipment{ID: 1, Name: "一号焊接机", Status: 1}, MonitoringStatus: "active"}, nil
}
func (s *testStore) History(context.Context, int64, HistoryFilter) ([]DataPoint, error) {
	return []DataPoint{{MetricName: "temperature", MetricValue: "68", MetricUnit: "C"}}, nil
}
func (s *testStore) OEE(context.Context, int64, DateRange) (OEE, error) {
	return OEE{EquipmentID: 1, EquipmentName: "一号焊接机", OEE: 75}, nil
}
func (s *testStore) Progress(context.Context, ProgressFilter) (Progress, error) {
	return Progress{PlanID: 1, TotalTasks: 2, ProgressRate: 50}, nil
}
func (s *testStore) Alerts(context.Context, AlertFilter) ([]Alert, error) {
	return []Alert{{ID: "1_offline", EquipmentID: 1, Name: "设备离线", Severity: "high"}}, nil
}
func (s *testStore) Acknowledge(context.Context, string, int64) error { return nil }
func TestHandlerListsAndCreatesEquipment(t *testing.T) {
	store := &testStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/production/api/equipment/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "EQ-WELD-01") {
		t.Fatal(recorder.Code, recorder.Body.String())
	}
	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/equipment/", strings.NewReader(`{"name":"喷涂线","code":"EQ-PAINT-01","maintenance_cycle":30,"status":1}`)))
	if recorder.Code != http.StatusOK || store.created.Name != "喷涂线" {
		t.Fatal(recorder.Code, recorder.Body.String(), store.created)
	}
}

func TestHandlerProvidesMonitoringAndAlertAPIs(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&testStore{}).Register(mux)
	for _, path := range []string{
		"/production/api/monitor/realtime/", "/production/api/monitor/status/1/", "/production/api/monitor/data/1/?metric_name=temperature",
		"/production/api/monitor/oee/1/", "/production/api/monitor/progress/?plan_id=1", "/production/api/alert/?severity=high",
	} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, path, nil))
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("%s: %d %s", path, recorder.Code, recorder.Body.String())
		}
	}
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/alert/acknowledge/1_offline/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
		t.Fatal(recorder.Code, recorder.Body.String())
	}
}
