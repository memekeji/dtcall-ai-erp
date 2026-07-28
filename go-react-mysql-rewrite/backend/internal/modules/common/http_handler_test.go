package common

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestDailyQuoteIsAvailableFromBothLegacyPrefixes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler().Register(mux)

	for _, target := range []string{"/common/daily-quote/", "/api/common/daily-quote/"} {
		rr := httptest.NewRecorder()
		mux.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, target, nil))
		if rr.Code != http.StatusOK {
			t.Fatalf("%s: unexpected status: %d", target, rr.Code)
		}
		var payload struct {
			Code int `json:"code"`
			Data struct {
				Text   string `json:"text"`
				Author string `json:"author"`
			} `json:"data"`
		}
		if err := json.Unmarshal(rr.Body.Bytes(), &payload); err != nil {
			t.Fatalf("%s: decode response: %v", target, err)
		}
		if payload.Code != 0 || payload.Data.Text == "" || payload.Data.Author == "" {
			t.Fatalf("%s: unexpected payload: %#v", target, payload)
		}
	}
}
