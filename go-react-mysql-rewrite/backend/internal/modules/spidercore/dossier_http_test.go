package spidercore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type dossierStore struct{ fakeStore }

func (s *dossierStore) DossierByCustomer(_ context.Context, customerID int64) (EnterpriseProfile, []PublicRecord, error) {
	return EnterpriseProfile{ID: 9, CustomerID: customerID, Name: "华东制造", Confidence: .9}, []PublicRecord{{ID: 4, ProfileID: 9, Title: "智能检测装置"}}, nil
}

func TestDossierCustomerRouteReturnsProfileEnvelope(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&dossierStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/spider/dossier/customer/12/?section=contacts&page=1&limit=20", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"customer_id":12`) || !strings.Contains(recorder.Body.String(), `"public_records"`) {
		t.Fatalf("dossier response: %d %s", recorder.Code, recorder.Body.String())
	}

	invalid := httptest.NewRecorder()
	mux.ServeHTTP(invalid, httptest.NewRequest(http.MethodGet, "/spider/dossier/customer/12/?section=unknown", nil))
	if invalid.Code != http.StatusBadRequest || !strings.Contains(invalid.Body.String(), "未知的档案分组") {
		t.Fatalf("invalid dossier section: %d %s", invalid.Code, invalid.Body.String())
	}
}
