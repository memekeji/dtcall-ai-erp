package projectbase

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct{}

func (fakeStore) List(context.Context, string) ([]BaseItem, error) {
	return []BaseItem{{ID: 1, Name: "实施", Code: "impl"}}, nil
}
func (fakeStore) Create(context.Context, string, BaseInput) (BaseItem, error) {
	return BaseItem{ID: 2, Name: "新项"}, nil
}
func (fakeStore) Update(context.Context, string, int64, BaseInput) (BaseItem, error) {
	return BaseItem{ID: 3, Name: "更新"}, nil
}
func (fakeStore) Delete(context.Context, string, int64) error { return nil }

func TestProjectBaseDataRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(fakeStore{}).Register(mux)
	for _, item := range []struct{ method, path, body, want string }{
		{http.MethodGet, "/project/category/datalist/", "", "impl"},
		{http.MethodPost, "/project/category/add/", `{"name":"新项","code":"new"}`, "新项"},
		{http.MethodPost, "/project/stage/edit/3/", `{"name":"更新","code":"up"}`, "更新"},
		{http.MethodPost, "/project/worktype/delete/3/", "", "删除成功"},
	} {
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(item.method, item.path, strings.NewReader(item.body))
		req.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), item.want) {
			t.Fatalf("%s %s: %d %s", item.method, item.path, rec.Code, rec.Body.String())
		}
	}
}
