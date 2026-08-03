package productiondata

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type handlerTestStore struct {
	collection CollectionInput
	sop        SOPInput
	copiedID   int64
}

func (s *handlerTestStore) ListCollections(context.Context) ([]Collection, error) {
	return []Collection{{ID: 1, ParameterName: "温度"}}, nil
}
func (s *handlerTestStore) CreateCollection(_ context.Context, value CollectionInput) (int64, error) {
	s.collection = value
	return 2, nil
}
func (s *handlerTestStore) UpdateCollection(context.Context, int64, CollectionInput) error {
	return nil
}
func (s *handlerTestStore) DeleteCollection(context.Context, int64) error { return nil }
func (s *handlerTestStore) ListSOPs(context.Context) ([]SOP, error) {
	return []SOP{{ID: 3, Code: "SOP-001", Name: "装配"}}, nil
}
func (s *handlerTestStore) CreateSOP(_ context.Context, value SOPInput) (int64, error) {
	s.sop = value
	return 4, nil
}
func (s *handlerTestStore) UpdateSOP(context.Context, int64, SOPInput) error { return nil }
func (s *handlerTestStore) DeleteSOP(context.Context, int64) error           { return nil }
func (s *handlerTestStore) CopySOP(_ context.Context, id int64) (int64, error) {
	s.copiedID = id
	return 5, nil
}

func TestHandlerCreatesCollectionAndDerivesNormalStatus(t *testing.T) {
	store := &handlerTestStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	body := `{"task_id":7,"equipment_id":8,"parameter_name":" 温度 ","parameter_value":88.5,"unit":"℃","standard_min":70,"standard_max":90}`
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/data/", strings.NewReader(body)))
	if recorder.Code != http.StatusOK || store.collection.ParameterName != "温度" || !store.collection.IsNormal {
		t.Fatal(recorder.Code, recorder.Body.String(), store.collection)
	}
}

func TestHandlerRejectsCollectionWithoutTask(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&handlerTestStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/data/", strings.NewReader(`{"equipment_id":8,"parameter_name":"温度","parameter_value":88,"unit":"℃"}`)))
	if !strings.Contains(recorder.Body.String(), "数据采集参数错误") {
		t.Fatal(recorder.Body.String())
	}
}

func TestHandlerAcceptsDatetimeLocalCollectionTime(t *testing.T) {
	store := &handlerTestStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	body := `{"task_id":7,"equipment_id":8,"parameter_name":"温度","parameter_value":88.5,"unit":"℃","collect_time":"2026-08-03T13:10"}`
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/data/", strings.NewReader(body)))
	if recorder.Code != http.StatusOK || store.collection.CollectTime != "2026-08-03 13:10:00" {
		t.Fatal(recorder.Code, recorder.Body.String(), store.collection.CollectTime)
	}
}

func TestHandlerCopiesSOP(t *testing.T) {
	store := &handlerTestStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/sop/3/copy/", nil))
	if recorder.Code != http.StatusOK || store.copiedID != 3 || !strings.Contains(recorder.Body.String(), "复制成功") {
		t.Fatal(recorder.Code, recorder.Body.String(), store.copiedID)
	}
}
