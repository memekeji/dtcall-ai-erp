package customerprofile

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /customer/list/data/", h.list)
	mux.HandleFunc("POST /customer/create/", h.create)
	mux.HandleFunc("POST /customer/edit/{id}/", h.edit)
	mux.HandleFunc("POST /customer/delete/{id}/", h.delete)
}

func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	sourceID, _ := parseID(r.URL.Query().Get("customer_source"))
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("customer_name")), SourceID: sourceID, Page: positive(r.URL.Query().Get("page"), 1), Limit: positive(r.URL.Query().Get("limit"), 20)}
	items, count, err := h.store.List(r.Context(), userID, filter)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "客户加载失败", "data": []Customer{}})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "", "count": count, "data": items})
}

func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	input, message := parseInput(r)
	if message != "" {
		output(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(r.Context(), userID, input)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "客户保存失败"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "客户添加成功！", "data": map[string]any{"id": item.ID}})
}

func (h Handler) edit(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	id, valid := exactPathID(r, "/customer/edit/")
	if !valid {
		http.NotFound(w, r)
		return
	}
	input, message := parseInput(r)
	if message != "" || h.store.Update(r.Context(), userID, id, input) != nil {
		if message != "" {
			output(w, map[string]any{"code": 1, "msg": message})
			return
		}
		output(w, map[string]any{"code": 1, "msg": "客户不存在或无权限操作"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "客户信息更新成功！"})
}

func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	id, valid := exactPathID(r, "/customer/delete/")
	if !valid {
		http.NotFound(w, r)
		return
	}
	if h.store.MoveToPublic(r.Context(), userID, id) != nil {
		output(w, map[string]any{"code": 1, "msg": "客户不存在或无权限操作"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "客户已成功移入公海"})
}

func parseInput(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	values := []string{"customer_source", "grade_id", "industry_id", "services_id"}
	numbers := make([]int64, len(values))
	for index, field := range values {
		value, err := parseOptionalID(r.FormValue(field))
		if err != nil {
			return Input{}, "客户基础数据必须是有效数字"
		}
		numbers[index] = value
	}
	input := Input{Name: strings.TrimSpace(r.FormValue("name")), SourceID: numbers[0], GradeID: numbers[1], IndustryID: numbers[2], ServicesID: numbers[3], Province: strings.TrimSpace(r.FormValue("province")), City: strings.TrimSpace(r.FormValue("city")), District: strings.TrimSpace(r.FormValue("district")), Town: strings.TrimSpace(r.FormValue("town")), Address: strings.TrimSpace(r.FormValue("address")), Content: strings.TrimSpace(r.FormValue("content")), Market: strings.TrimSpace(r.FormValue("market")), Remark: strings.TrimSpace(r.FormValue("remark")), TaxBank: strings.TrimSpace(r.FormValue("tax_bank")), TaxBankSN: strings.TrimSpace(r.FormValue("tax_banksn")), TaxNum: strings.TrimSpace(r.FormValue("tax_num")), TaxMobile: strings.TrimSpace(r.FormValue("tax_mobile")), TaxAddress: strings.TrimSpace(r.FormValue("tax_address"))}
	if input.Name == "" {
		return Input{}, "请填写客户名称"
	}
	return input, ""
}

func parseID(value string) (int64, bool) {
	parsed, err := strconv.ParseInt(strings.TrimSpace(value), 10, 64)
	return parsed, err == nil && parsed > 0
}
func parseOptionalID(value string) (int64, error) {
	value = strings.TrimSpace(value)
	if value == "" {
		return 0, nil
	}
	return strconv.ParseInt(value, 10, 64)
}
func exactPathID(r *http.Request, prefix string) (int64, bool) {
	raw := r.PathValue("id")
	if r.URL.Path != prefix+raw+"/" {
		return 0, false
	}
	return parseID(raw)
}
func positive(raw string, fallback int) int {
	value, err := strconv.Atoi(raw)
	if err != nil || value < 1 {
		return fallback
	}
	return value
}
func unauthenticated(w http.ResponseWriter) {
	output(w, map[string]any{"code": 401, "msg": "登录已过期"})
}
func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
