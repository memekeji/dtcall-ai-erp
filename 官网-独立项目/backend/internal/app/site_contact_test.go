package app

import (
	"os"
	"path/filepath"
	"testing"
)

func TestSiteContactDefaultsAndLegacyMigration(t *testing.T) {
	t.Setenv("DTCALL_SITE_MYSQL_DSN", "")
	for _, fixture := range []struct {
		name, data, company, phone, email, address string
	}{
		{"fresh", "", "广州米姆信息科技有限公司", "020-87581205/14737363737", "sw@51miimu.com", "广州市天河区高普路38号405-415"},
		{"legacy", `{"site":{"phone":"400-888-2026","email":"business@dtcall.com","address":"中国 · 企业数字化服务中心"}}`, "广州米姆信息科技有限公司", "020-87581205/14737363737", "sw@51miimu.com", "广州市天河区高普路38号405-415"},
		{"custom", `{"site":{"company":"Custom","phone":"10086","email":"contact@example.com","address":"Custom address"}}`, "Custom", "10086", "contact@example.com", "Custom address"},
	} {
		t.Run(fixture.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "site.json")
			if fixture.data != "" {
				if err := os.WriteFile(path, []byte(fixture.data), 0600); err != nil {
					t.Fatal(err)
				}
			}
			store, err := NewStore(path)
			if err != nil {
				t.Fatal(err)
			}
			site := store.Snapshot().Site
			if site.Company != fixture.company || site.Phone != fixture.phone || site.Email != fixture.email || site.Address != fixture.address {
				t.Fatalf("unexpected contact: %q, %q, %q, %q", site.Company, site.Phone, site.Email, site.Address)
			}
		})
	}
}
