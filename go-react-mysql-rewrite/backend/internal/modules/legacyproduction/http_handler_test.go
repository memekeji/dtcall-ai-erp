package legacyproduction

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestHandlerRedirectsLegacyProductionPagesToReactModules(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler().Register(mux)

	for path, expected := range map[string]string{
		"/production/task/plan/":        "/#production-plans",
		"/production/material/request/": "/#production-material-requests",
		"/production/scheduling/gantt/": "/#production-scheduling",
		"/production/data/source/":      "/#production-data-pipeline",
	} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, path, nil))
		if recorder.Code != http.StatusFound || recorder.Header().Get("Location") != expected {
			t.Fatalf("%s: status=%d location=%q, expected %q", path, recorder.Code, recorder.Header().Get("Location"), expected)
		}
	}
}
