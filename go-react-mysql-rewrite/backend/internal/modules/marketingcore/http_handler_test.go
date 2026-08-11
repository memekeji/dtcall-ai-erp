package marketingcore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct{ campaign Campaign }

func (f *fakeStore) Dashboard(context.Context) (Dashboard, error) {
	return Dashboard{Campaigns: []Campaign{f.campaign}, Credentials: []Credential{}}, nil
}
func (f *fakeStore) ListCredentials(context.Context) ([]Credential, error) {
	return []Credential{}, nil
}
func (f *fakeStore) CreateCredential(context.Context, CredentialInput, int64) (Credential, error) {
	return Credential{ID: 1, Name: "SMTP", Channel: ChannelEmail, Status: CredentialUnconfigured}, nil
}
func (f *fakeStore) ValidateCredential(context.Context, int64) (Credential, error) {
	return Credential{ID: 1, Status: CredentialLiveVerified}, nil
}
func (f *fakeStore) TestSend(context.Context, int64, TestSendInput) (Credential, string, error) {
	return Credential{ID: 1, Status: CredentialLiveVerified}, "test-1", nil
}
func (f *fakeStore) ListCampaigns(context.Context) ([]Campaign, error) {
	return []Campaign{f.campaign}, nil
}
func (f *fakeStore) CreateCampaign(context.Context, CampaignInput, int64) (Campaign, error) {
	return Campaign{ID: 2, Status: CampaignDraft}, nil
}
func (f *fakeStore) Action(context.Context, int64, string, int64) (Campaign, error) {
	f.campaign.Status = CampaignRunning
	return f.campaign, nil
}

func TestHandlerServesCredentialCampaignAndActionEndpoints(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{campaign: Campaign{ID: 1, Name: "夏季活动", Status: CampaignApproved}}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	for _, item := range []struct{ method, path, body string }{
		{http.MethodGet, "/marketing/api/dashboard/", ""},
		{http.MethodPost, "/marketing/api/credentials/", `{"name":"SMTP","channel":"email","provider":"smtp","payload":{"password":"secret"}}`},
		{http.MethodPost, "/marketing/api/credentials/1/validate/", "{}"},
		{http.MethodPost, "/marketing/api/credentials/1/test-send/", `{"recipient":"buyer@example.com"}`},
		{http.MethodGet, "/marketing/api/campaigns/", ""},
		{http.MethodPost, "/marketing/api/campaigns/", `{"name":"夏季活动","objective":"新品触达","steps":[{"key":"email","position":1,"channel":"email","template_body":"您好"}]}`},
		{http.MethodPost, "/marketing/api/campaigns/1/action/", `{"action":"start"}`},
	} {
		r := httptest.NewRecorder()
		q := httptest.NewRequest(item.method, item.path, strings.NewReader(item.body))
		q.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(r, q)
		if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), `"code":0`) {
			t.Fatalf("%s %s: %d %s", item.method, item.path, r.Code, r.Body.String())
		}
	}
}

func TestHandlerRejectsMarketingWritesWithoutLogin(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/marketing/api/campaigns/", strings.NewReader(`{"name":"夏季活动","objective":"新品触达","steps":[{"key":"email","position":1,"channel":"email","template_body":"您好"}]}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusUnauthorized || !strings.Contains(response.Body.String(), `"code":401`) {
		t.Fatalf("unexpected unauthenticated response: %d %s", response.Code, response.Body.String())
	}
}

func TestHandlerRejectsMarketingAPIReadsWithoutLogin(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	for _, path := range []string{"/marketing/api/dashboard/", "/marketing/api/credentials/", "/marketing/api/campaigns/"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusUnauthorized || !strings.Contains(response.Body.String(), `"code":401`) {
			t.Fatalf("unexpected unauthenticated response for %s: %d %s", path, response.Code, response.Body.String())
		}
	}
}

func TestHandlerRedirectsLegacyMarketingPage(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/marketing/", nil))
	if response.Code != http.StatusTemporaryRedirect || response.Header().Get("Location") != "/#marketing" {
		t.Fatalf("unexpected redirect: %d %q", response.Code, response.Header().Get("Location"))
	}
}
