package spidercore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type extendedAssetHTTPStore struct{ fakeStore }

func (s *extendedAssetHTTPStore) ListExtendedAssetRecords(_ context.Context, profileID int64, kind string) (map[string][]ExtendedAssetRecord, error) {
	return map[string][]ExtendedAssetRecord{kind: {{ProfileID: profileID, Kind: kind, Fields: map[string]any{"name": "智能调度平台", "registration_number": "2026SR0001"}}}}, nil
}
func (s *extendedAssetHTTPStore) CreateExtendedAssetRecord(_ context.Context, input ExtendedAssetRecordInput) (ExtendedAssetRecord, error) {
	return ExtendedAssetRecord{ID: 31, ProfileID: input.ProfileID, Kind: input.Kind, Fields: input.Fields}, nil
}
func (s *extendedAssetHTTPStore) UpdateExtendedAssetRecord(_ context.Context, kind string, id int64, input ExtendedAssetRecordInput) (ExtendedAssetRecord, error) {
	return ExtendedAssetRecord{ID: id, ProfileID: input.ProfileID, Kind: kind, Fields: input.Fields}, nil
}
func (s *extendedAssetHTTPStore) DeleteExtendedAssetRecord(context.Context, string, int64) error {
	return nil
}

func TestExtendedAssetRoutesKeepSpecializedModelsOutsideLegacyDossier(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&extendedAssetHTTPStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/spider/api/extended-dossier-records/?profile_id=7&kind=software_copyrights", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"software_copyrights"`) || !strings.Contains(recorder.Body.String(), `"registration_number":"2026SR0001"`) {
		t.Fatalf("specialized asset response: %d %s", recorder.Code, recorder.Body.String())
	}

	invalid := httptest.NewRecorder()
	mux.ServeHTTP(invalid, httptest.NewRequest(http.MethodGet, "/spider/api/extended-dossier-records/?profile_id=7&kind=ip_assets", nil))
	if invalid.Code != http.StatusBadRequest || !strings.Contains(invalid.Body.String(), "企业扩展档案参数无效") {
		t.Fatalf("legacy dossier kind must remain separate: %d %s", invalid.Code, invalid.Body.String())
	}
}
