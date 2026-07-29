package contractcore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) registerContracts(m *http.ServeMux) {
	m.HandleFunc("GET /contract/sales/datalist/", h.contractList)
	m.HandleFunc("POST /contract/sales/add/", h.contractCreate)
	m.HandleFunc("POST /contract/sales/update/{id}/", h.contractUpdate)
	m.HandleFunc("POST /contract/sales/del/", h.contractDelete)
}

func (h Handler) contractList(w http.ResponseWriter, r *http.Request) {
	status := int64(-1)
	if raw := strings.TrimSpace(r.URL.Query().Get("status")); raw != "" {
		parsed, err := strconv.ParseInt(raw, 10, 64)
		if err != nil || parsed < 0 || parsed > 4 {
			out(w, map[string]any{"code": 1, "msg": "审核状态参数错误", "data": []Contract{}})
			return
		}
		status = parsed
	}
	items, count, err := h.contracts.ListContracts(r.Context(), ContractFilter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Status: status, Page: contractPositive(r.URL.Query().Get("page"), 1), Limit: contractPositive(r.URL.Query().Get("limit"), 20)})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "合同加载失败", "data": []Contract{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}

func (h Handler) contractCreate(w http.ResponseWriter, r *http.Request) {
	input, message := contractInput(r)
	if message != "" {
		out(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.contracts.CreateContract(r.Context(), input)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "添加失败，请检查合同编号是否重复"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "添加成功", "data": map[string]int64{"id": item.ID}})
}

func (h Handler) contractUpdate(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	input, message := contractInput(r)
	if err != nil || id < 1 || message != "" {
		out(w, map[string]any{"code": 1, "msg": "请填写合同必填信息"})
		return
	}
	if err := h.contracts.UpdateContract(r.Context(), id, input); err != nil {
		out(w, map[string]any{"code": 1, "msg": "合同不存在或无法更新"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "更新成功"})
}

func (h Handler) contractDelete(w http.ResponseWriter, r *http.Request) {
	var payload struct {
		ID  int64   `json:"id"`
		IDs []int64 `json:"ids"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		out(w, map[string]any{"code": 1, "msg": "缺少合同ID"})
		return
	}
	if payload.ID > 0 {
		payload.IDs = append(payload.IDs, payload.ID)
	}
	if len(payload.IDs) == 0 {
		out(w, map[string]any{"code": 1, "msg": "缺少合同ID"})
		return
	}
	for _, id := range payload.IDs {
		if id < 1 {
			out(w, map[string]any{"code": 1, "msg": "缺少合同ID"})
			return
		}
	}
	if err := h.contracts.DeleteContract(r.Context(), payload.IDs); err != nil {
		out(w, map[string]any{"code": 1, "msg": "未找到可删除的合同记录"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "删除成功"})
}

func contractInput(r *http.Request) (ContractInput, string) {
	_ = r.ParseForm()
	input := ContractInput{Code: strings.TrimSpace(r.FormValue("code")), Name: strings.TrimSpace(r.FormValue("name")), Customer: strings.TrimSpace(r.FormValue("customer")), Cost: strings.TrimSpace(r.FormValue("cost")), Content: strings.TrimSpace(r.FormValue("content")), Remark: strings.TrimSpace(r.FormValue("remark")), Tax: strings.TrimSpace(r.FormValue("tax")), TaxIncluded: r.FormValue("is_tax") == "true" || r.FormValue("is_tax") == "1"}
	var ok bool
	if input.CustomerID, ok = contractInt(r.FormValue("customer_id")); !ok {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.CategoryID, ok = contractInt(r.FormValue("category_id")); !ok {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.Types, ok = contractInt(r.FormValue("types")); !ok || input.Types < 1 || input.Types > 3 {
		return ContractInput{}, "请填写合同必填信息"
	}
	var err error
	if input.SignTime, err = contractDate(r.FormValue("sign_time")); err != nil {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.StartTime, err = contractDate(r.FormValue("start_time")); err != nil {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.EndTime, err = contractDate(r.FormValue("end_time")); err != nil || input.EndTime < input.StartTime {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.Code == "" || input.Name == "" || input.Customer == "" || input.Cost == "" {
		return ContractInput{}, "请填写合同必填信息"
	}
	if _, err := strconv.ParseFloat(input.Cost, 64); err != nil {
		return ContractInput{}, "请填写合同必填信息"
	}
	if input.Tax == "" {
		input.Tax = "0"
	}
	if _, err := strconv.ParseFloat(input.Tax, 64); err != nil {
		return ContractInput{}, "请填写合同必填信息"
	}
	return input, ""
}

func contractInt(raw string) (int64, bool) {
	value, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64)
	return value, err == nil && value > 0
}

func contractDate(raw string) (int64, error) {
	raw = strings.TrimSpace(raw)
	if value, err := strconv.ParseInt(raw, 10, 64); err == nil && value > 0 {
		return value, nil
	}
	value, err := time.ParseInLocation("2006-01-02", raw, time.Local)
	if err != nil {
		return 0, err
	}
	return value.Unix(), nil
}

func contractPositive(raw string, fallback int) int {
	value, err := strconv.Atoi(raw)
	if err != nil || value < 1 {
		return fallback
	}
	return value
}
