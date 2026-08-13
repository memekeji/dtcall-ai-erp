package systemtask

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

type memoryStore struct {
	items []Task
	runs  []Run
}

type recordingAuthorizer struct{ permissions []string }

func (a *recordingAuthorizer) Require(permission string, next http.Handler) http.Handler {
	a.permissions = append(a.permissions, permission)
	return next
}

func (s *memoryStore) List(_ context.Context, query Query) (Page, error) {
	items := make([]Task, 0, len(s.items))
	for _, item := range s.items {
		if query.Search != "" && !strings.Contains(item.Name, query.Search) {
			continue
		}
		if query.Status != "" && item.Status != query.Status {
			continue
		}
		items = append(items, item)
	}
	return Page{Items: items, Total: len(items), Page: query.Page, PageSize: query.PageSize}, nil
}
func (s *memoryStore) Get(_ context.Context, id int64) (Task, error) {
	for _, item := range s.items {
		if item.ID == id {
			return item, nil
		}
	}
	return Task{}, errNotFound
}
func (s *memoryStore) Save(_ context.Context, task Task) (Task, error) {
	if task.ID == 0 {
		task.ID = int64(len(s.items) + 1)
		s.items = append(s.items, task)
		return task, nil
	}
	for i := range s.items {
		if s.items[i].ID == task.ID {
			s.items[i] = task
			return task, nil
		}
	}
	return Task{}, errNotFound
}
func (s *memoryStore) Toggle(_ context.Context, id int64) (Task, error) {
	task, err := s.Get(context.Background(), id)
	if err != nil {
		return task, err
	}
	if task.Status == "active" {
		task.Status = "inactive"
	} else {
		task.Status = "active"
	}
	return s.Save(context.Background(), task)
}
func (s *memoryStore) Trigger(_ context.Context, id int64, requestedAt time.Time) (Run, error) {
	task, err := s.Get(context.Background(), id)
	if err != nil {
		return Run{}, err
	}
	task.LastRunTime = &requestedAt
	task.RunCount++
	if _, err = s.Save(context.Background(), task); err != nil {
		return Run{}, err
	}
	run := Run{ID: int64(len(s.runs) + 1), TaskID: id, Status: "queued", TriggerType: "manual", StartedAt: requestedAt}
	s.runs = append(s.runs, run)
	return run, nil
}
func (s *memoryStore) ListRuns(_ context.Context, id int64) ([]Run, error) {
	out := []Run{}
	for _, run := range s.runs {
		if run.TaskID == id {
			out = append(out, run)
		}
	}
	return out, nil
}

func request(t *testing.T, mux *http.ServeMux, method, target string, values url.Values) *httptest.ResponseRecorder {
	t.Helper()
	var body *strings.Reader
	if values == nil {
		body = strings.NewReader("")
	} else {
		body = strings.NewReader(values.Encode())
	}
	r := httptest.NewRequest(method, target, body)
	if values != nil {
		r.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	}
	w := httptest.NewRecorder()
	mux.ServeHTTP(w, r)
	return w
}

func TestHandlerListsAndFiltersTasks(t *testing.T) {
	store := &memoryStore{items: []Task{{ID: 1, Name: "日报同步", Status: "active"}, {ID: 2, Name: "月度汇总", Status: "inactive"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	w := request(t, mux, http.MethodGet, "/system/task/?search=%E6%97%A5&status=active", nil)
	if w.Code != http.StatusOK {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
	var body struct {
		Code int  `json:"code"`
		Data Page `json:"data"`
	}
	if err := json.NewDecoder(w.Body).Decode(&body); err != nil {
		t.Fatal(err)
	}
	if body.Code != 0 || body.Data.Total != 1 || body.Data.Items[0].Name != "日报同步" {
		t.Fatalf("unexpected result: %#v", body)
	}
}

func TestHandlerCreatesEditsAndTogglesTask(t *testing.T) {
	store := &memoryStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	values := url.Values{"name": {"库存同步"}, "command": {"inventory.sync"}, "cron_expression": {"0 * * * *"}, "status": {"inactive"}}
	if w := request(t, mux, http.MethodPost, "/system/task/add/", values); w.Code != http.StatusOK {
		t.Fatalf("create status=%d body=%s", w.Code, w.Body.String())
	}
	if len(store.items) != 1 || store.items[0].Status != "inactive" {
		t.Fatalf("created=%#v", store.items)
	}
	if w := request(t, mux, http.MethodPost, "/system/task/1/edit/", url.Values{"name": {"库存定时同步"}, "command": {"inventory.sync"}, "cron_expression": {"0 * * * *"}, "status": {"inactive"}}); w.Code != http.StatusOK {
		t.Fatalf("edit status=%d", w.Code)
	}
	if store.items[0].Name != "库存定时同步" {
		t.Fatalf("name=%q", store.items[0].Name)
	}
	if w := request(t, mux, http.MethodPost, "/system/task/1/toggle/", nil); w.Code != http.StatusOK {
		t.Fatalf("toggle status=%d", w.Code)
	}
	if store.items[0].Status != "active" {
		t.Fatalf("status=%q", store.items[0].Status)
	}
}

func TestHandlerRecordsManualTriggerWithoutExecutingCommand(t *testing.T) {
	store := &memoryStore{items: []Task{{ID: 1, Name: "数据同步", Command: "dangerous shell command", Status: "active"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	w := request(t, mux, http.MethodPost, "/system/task/1/trigger/", nil)
	if w.Code != http.StatusOK {
		t.Fatalf("trigger status=%d body=%s", w.Code, w.Body.String())
	}
	if len(store.runs) != 1 || store.runs[0].Status != "queued" || store.items[0].RunCount != 1 {
		t.Fatalf("runs=%#v tasks=%#v", store.runs, store.items)
	}
	w = request(t, mux, http.MethodGet, "/system/task/1/runs/", nil)
	if w.Code != http.StatusOK || !strings.Contains(w.Body.String(), "manual") {
		t.Fatalf("runs response=%d %s", w.Code, w.Body.String())
	}
}

func TestHandlerRejectsIncompleteTask(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&memoryStore{}).Register(mux)
	w := request(t, mux, http.MethodPost, "/system/task/add/", url.Values{"name": {"缺少计划"}})
	if w.Code != http.StatusBadRequest {
		t.Fatalf("status=%d body=%s", w.Code, w.Body.String())
	}
}

func TestHandlerUsesDjangoSystemTaskPermissions(t *testing.T) {
	auth := &recordingAuthorizer{}
	mux := http.NewServeMux()
	NewHandler(&memoryStore{items: []Task{{ID: 1, Name: "同步", Command: "sync", CronExpression: "* * * * *", Status: "inactive"}}}, WithAuthorizer(auth)).Register(mux)
	request(t, mux, http.MethodPost, "/system/task/1/edit/", url.Values{"name": {"同步"}, "command": {"sync"}, "cron_expression": {"* * * * *"}, "status": {"inactive"}})
	request(t, mux, http.MethodPost, "/system/task/1/toggle/", nil)
	got := strings.Join(auth.permissions, ",")
	for _, want := range []string{"system.view_systemtask", "system.add_systemtask", "system.change_systemtask"} {
		if !strings.Contains(got, want) {
			t.Fatalf("missing permission %q in %q", want, got)
		}
	}
}
