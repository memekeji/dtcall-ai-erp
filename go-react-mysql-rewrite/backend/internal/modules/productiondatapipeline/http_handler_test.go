package productiondatapipeline

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type handlerStore struct {
	source SourceInput
	task   TaskInput
	sorted struct {
		id   int64
		sort int
	}
}

func (s *handlerStore) ListSources(context.Context) ([]Source, error) {
	return []Source{{ID: 1, Code: "PLC-01", Name: "车间 PLC"}}, nil
}
func (s *handlerStore) GetSource(context.Context, int64) (Source, error) {
	return Source{ID: 1, Code: "PLC-01"}, nil
}
func (s *handlerStore) CreateSource(_ context.Context, v SourceInput) (int64, error) {
	s.source = v
	return 2, nil
}
func (s *handlerStore) UpdateSource(context.Context, int64, SourceInput) error { return nil }
func (s *handlerStore) DeleteSource(context.Context, int64) error              { return nil }
func (s *handlerStore) TestSource(context.Context, int64) (ConnectionResult, error) {
	return ConnectionResult{Success: true, Message: "连接成功"}, nil
}
func (s *handlerStore) CollectSource(context.Context, int64) (CollectionResult, error) {
	return CollectionResult{RecordCount: 2, SuccessCount: 2}, nil
}
func (s *handlerStore) ListMappings(context.Context, int64) ([]Mapping, error) {
	return []Mapping{}, nil
}
func (s *handlerStore) CreateMapping(context.Context, MappingInput) (int64, error) { return 3, nil }
func (s *handlerStore) UpdateMapping(context.Context, int64, MappingInput) error   { return nil }
func (s *handlerStore) DeleteMapping(context.Context, int64) error                 { return nil }
func (s *handlerStore) UpdateMappingSort(_ context.Context, id int64, sort int) error {
	s.sorted.id, s.sorted.sort = id, sort
	return nil
}
func (s *handlerStore) ListRecords(context.Context, string) ([]Record, error) { return []Record{}, nil }
func (s *handlerStore) GetRecord(context.Context, int64) (Record, error)      { return Record{}, nil }
func (s *handlerStore) ListPoints(context.Context, int64, int64) ([]DataPoint, error) {
	return []DataPoint{}, nil
}
func (s *handlerStore) ListTasks(context.Context, string) ([]Task, error) { return []Task{}, nil }
func (s *handlerStore) CreateTask(_ context.Context, v TaskInput) (int64, error) {
	s.task = v
	return 4, nil
}
func (s *handlerStore) UpdateTask(context.Context, int64, TaskInput) error { return nil }
func (s *handlerStore) DeleteTask(context.Context, int64) error            { return nil }
func (s *handlerStore) TriggerTask(context.Context, int64) (TaskRunResult, error) {
	return TaskRunResult{SuccessCount: 1}, nil
}

func TestHandlerCreatesSourceWithDefaults(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/data-sources/", strings.NewReader(`{"name":" 车间 PLC ","code":" PLC-01 ","source_type":"iot"}`)))
	if recorder.Code != http.StatusOK || store.source.Name != "车间 PLC" || store.source.Timeout != 30 || store.source.RetryCount != 3 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.source)
	}
}

func TestHandlerRejectsMappingWithoutSourcePath(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&handlerStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/data-mappings/", strings.NewReader(`{"data_source_id":1,"name":"温度","field_type":"float"}`)))
	if recorder.Code != http.StatusBadRequest || !strings.Contains(recorder.Body.String(), "数据映射参数错误") {
		t.Fatal(recorder.Code, recorder.Body.String())
	}
}

func TestHandlerUpdatesMappingSort(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPatch, "/production/api/data-mappings/8/sort/", strings.NewReader(`{"sort":12}`)))
	if recorder.Code != http.StatusOK || store.sorted.id != 8 || store.sorted.sort != 12 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.sorted)
	}
}

func TestHandlerCreatesTaskWithSources(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/data-collection-tasks/", strings.NewReader(`{"name":"每分钟采集","task_type":"scheduled","source_ids":[1,2],"interval_seconds":60}`)))
	if recorder.Code != http.StatusOK || store.task.Name != "每分钟采集" || len(store.task.SourceIDs) != 2 || store.task.TimeoutSeconds != 300 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.task)
	}
}
