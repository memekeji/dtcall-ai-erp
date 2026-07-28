package enterprise

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items   []Enterprise
	created EnterpriseInput
	updated EnterpriseInput
	editID  int64
}

func (s *fakeStore) List(context.Context) ([]Enterprise, error) { return s.items, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Enterprise, error) {
	for _, item := range s.items {
		if item.ID == id {
			return item, nil
		}
	}
	return Enterprise{}, ErrNotFound
}
func (s *fakeStore) Create(_ context.Context, input EnterpriseInput) (Enterprise, error) {
	s.created = input
	return Enterprise{ID: 8, Title: input.Title}, nil
}
func (s *fakeStore) Update(_ context.Context, id int64, input EnterpriseInput) error {
	s.editID, s.updated = id, input
	return nil
}

func TestEnterpriseRoutesPreserveLegacyListAndEditPaths(t *testing.T) {
	store := &fakeStore{items: []Enterprise{{ID: 7, Title: "示例企业", City: "上海", Bank: "中国银行", TaxNumber: "91310000", Status: 1}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/enterprise/enterprise_list/", nil))
	var listPayload map[string]any
	_ = json.Unmarshal(list.Body.Bytes(), &listPayload)
	if list.Code != http.StatusOK || listPayload["code"] != float64(0) || listPayload["data"].([]any)[0].(map[string]any)["tax_num"] != "91310000" {
		t.Fatalf("unexpected legacy list response: %d %#v", list.Code, listPayload)
	}

	detail := httptest.NewRecorder()
	mux.ServeHTTP(detail, httptest.NewRequest(http.MethodGet, "/enterprise/enterprise_add/7/", nil))
	var detailPayload map[string]any
	_ = json.Unmarshal(detail.Body.Bytes(), &detailPayload)
	if detail.Code != http.StatusOK || detailPayload["data"].(map[string]any)["title"] != "示例企业" {
		t.Fatalf("unexpected legacy edit detail response: %d %#v", detail.Code, detailPayload)
	}
}

func TestEnterpriseRoutesCreateAndEditLegacyForms(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	form := url.Values{"title": {"新企业"}, "city": {"杭州"}, "bank": {"工商银行"}, "bank_sn": {"6222"}, "tax_num": {"91330000"}, "phone": {"0571"}, "address": {"西湖区"}, "remark": {"测试"}, "status": {"1"}}

	create := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/enterprise/enterprise_add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(create, request)
	if create.Code != http.StatusOK || store.created.Title != "新企业" || store.created.TaxNumber != "91330000" || !strings.Contains(create.Body.String(), "保存成功") {
		t.Fatalf("legacy create was not preserved: %d %#v %s", create.Code, store.created, create.Body.String())
	}

	edit := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/enterprise/enterprise_add/7/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edit, request)
	if edit.Code != http.StatusOK || store.editID != 7 || store.updated.BankNumber != "6222" || !strings.Contains(edit.Body.String(), "保存成功") {
		t.Fatalf("legacy edit was not preserved: %d %#v %s", store.editID, store.updated, edit.Body.String())
	}
}
