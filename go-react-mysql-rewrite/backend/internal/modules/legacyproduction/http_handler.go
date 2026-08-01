package legacyproduction

import "net/http"

type Handler struct{}

func NewHandler() Handler { return Handler{} }

func (Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /production/", redirect)
}

func redirect(w http.ResponseWriter, r *http.Request) {
	target, ok := pageTargets[r.URL.Path]
	if !ok {
		for prefix, page := range prefixTargets {
			if len(r.URL.Path) >= len(prefix) && r.URL.Path[:len(prefix)] == prefix {
				target, ok = page, true
				break
			}
		}
	}
	if !ok {
		http.NotFound(w, r)
		return
	}
	http.Redirect(w, r, "/#"+target, http.StatusFound)
}

var pageTargets = map[string]string{
	"/production/":                       "production-plans",
	"/production/baseinfo/":              "production-procedures",
	"/production/procedure/":             "production-procedures",
	"/production/procedureset/":          "production-process-routes",
	"/production/bom/":                   "production-boms",
	"/production/equipment/":             "production-equipment",
	"/production/equipment/monitor/":     "production-monitoring",
	"/production/data/":                  "production-data",
	"/production/data/source/":           "production-data-pipeline",
	"/production/data/mapping/":          "production-data-pipeline",
	"/production/data/record/":           "production-data-pipeline",
	"/production/data/point/":            "production-data-pipeline",
	"/production/data/task/":             "production-data-pipeline",
	"/production/sop/":                   "production-data",
	"/production/task/":                  "production-tasks",
	"/production/task/plan/":             "production-plans",
	"/production/task/execution/":        "production-tasks",
	"/production/quality/":               "production-quality",
	"/production/process/":               "production-process-routes",
	"/production/technology/":            "production-scheduling",
	"/production/scheduling/optimize/":   "production-scheduling",
	"/production/scheduling/bottleneck/": "production-scheduling",
	"/production/scheduling/gantt/":      "production-scheduling",
	"/production/delivery/prediction/":   "production-scheduling",
	"/production/monitor/realtime/":      "production-monitoring",
	"/production/monitor/progress/":      "production-monitoring",
	"/production/alert/":                 "production-monitoring",
	"/production/analysis/":              "production-statistics",
	"/production/statistics/summary/":    "production-statistics",
	"/production/statistics/trend/":      "production-statistics",
	"/production/statistics/quality/":    "production-statistics",
	"/production/statistics/equipment/":  "production-statistics",
	"/production/statistics/labor/":      "production-statistics",
	"/production/statistics/cost/":       "production-statistics",
	"/production/statistics/delivery/":   "production-statistics",
	"/production/statistics/report/":     "production-statistics",
	"/production/order/change/":          "production-order-changes",
	"/production/line/dayplan/":          "production-line-day-plans",
	"/production/material/":              "production-material-issue",
	"/production/material/request/":      "production-material-requests",
	"/production/material/issue/":        "production-material-issue",
	"/production/material/return/":       "production-material-return",
	"/production/material/scrap/":        "production-material-scrap",
	"/production/completion/report/":     "production-completion",
	"/production/completion/red-flush/":  "production-completion",
	"/production/product/receipt/":       "production-product-receipts",
	"/production/order/confirmation/":    "production-material-confirmations",
	"/production/resource/consumption/":  "production-material-confirmations",
}

var prefixTargets = map[string]string{
	"/production/procedure/":             "production-procedures",
	"/production/procedureset/":          "production-process-routes",
	"/production/bom/":                   "production-boms",
	"/production/equipment/":             "production-equipment",
	"/production/data/":                  "production-data-pipeline",
	"/production/sop/":                   "production-data",
	"/production/task/plan/":             "production-plans",
	"/production/task/execution/":        "production-tasks",
	"/production/quality/":               "production-quality",
	"/production/process/":               "production-process-routes",
	"/production/scheduling/simulation/": "production-scheduling",
	"/production/delivery/prediction/":   "production-scheduling",
	"/production/monitor/status/":        "production-monitoring",
	"/production/monitor/data/":          "production-monitoring",
	"/production/monitor/oee/":           "production-monitoring",
	"/production/monitor/progress/":      "production-monitoring",
	"/production/alert/acknowledge/":     "production-monitoring",
	"/production/order/change/":          "production-order-changes",
	"/production/line/dayplan/":          "production-line-day-plans",
	"/production/material/request/":      "production-material-requests",
	"/production/material/issue/":        "production-material-issue",
	"/production/material/return/":       "production-material-return",
	"/production/material/scrap/":        "production-material-scrap",
	"/production/completion/report/":     "production-completion",
	"/production/completion/red-flush/":  "production-completion",
	"/production/product/receipt/":       "production-product-receipts",
}
