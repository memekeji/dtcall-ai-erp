package financecore

import (
	"encoding/csv"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) registerBank(m *http.ServeMux) {
	m.HandleFunc("GET /finance/statistics/", h.statistics)
	m.HandleFunc("GET /finance/statistics/reimbursement/", h.statistics)
	m.HandleFunc("GET /finance/statistics/invoice/", h.statistics)
	m.HandleFunc("GET /finance/statistics/receiveinvoice/", h.statistics)
	m.HandleFunc("GET /finance/statistics/paymentreceive/", h.statistics)
	m.HandleFunc("GET /finance/statistics/payment/", h.statistics)
	m.HandleFunc("GET /finance/advanced/bank-import-template/", h.bankAliases)
	m.HandleFunc("POST /finance/advanced/bank-import-template/", h.saveBankAliases)
	m.HandleFunc("POST /finance/advanced/bank-transaction/import/", h.importBankTransactions)
	m.HandleFunc("POST /finance/advanced/bank-reconciliation/import/", h.importBankReconciliation)
	m.HandleFunc("GET /finance/advanced/bank-reconciliation/{id}/compare/", h.compareBankReconciliation)
}

func (h Handler) statistics(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	if h.statisticsStore == nil {
		out(w, map[string]any{"code": 1, "msg": "财务统计服务未配置"})
		return
	}
	data, err := h.statisticsStore.FinanceDashboard(r.Context())
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取统计数据失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": data})
}

func (h Handler) bankAliases(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	if h.bank == nil {
		out(w, map[string]any{"code": 1, "msg": "银行流水服务未配置"})
		return
	}
	aliases, err := h.bank.BankImportAliases(r.Context())
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取导入模板失败"})
		return
	}
	out(w, map[string]any{"code": 0, "data": map[string]any{"aliases": aliases}})
}

func (h Handler) saveBankAliases(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	if h.bank == nil {
		out(w, map[string]any{"code": 1, "msg": "银行流水服务未配置"})
		return
	}
	var payload struct {
		Aliases map[string][]string `json:"aliases"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		out(w, map[string]any{"code": 1, "msg": "无效的JSON数据"})
		return
	}
	aliases, err := cleanBankAliases(payload.Aliases)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "字段别名配置不合法"})
		return
	}
	aliases, err = h.bank.SaveBankImportAliases(r.Context(), aliases)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "保存成功", "data": map[string]any{"aliases": aliases}})
}

func (h Handler) importBankTransactions(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.uid(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if h.bank == nil {
		out(w, map[string]any{"code": 1, "msg": "银行流水服务未配置"})
		return
	}
	var payload struct {
		AccountID         int64            `json:"account_id"`
		Rows              []map[string]any `json:"rows"`
		AutoCreateRelated bool             `json:"auto_create_related"`
	}
	if err := decodeBankImportRequest(r, &payload); err != nil {
		out(w, map[string]any{"code": 1, "msg": err.Error()})
		return
	}
	if payload.AccountID < 1 {
		out(w, map[string]any{"code": 1, "msg": "缺少资金账户"})
		return
	}
	if len(payload.Rows) == 0 {
		out(w, map[string]any{"code": 1, "msg": "缺少导入流水数据"})
		return
	}
	result, err := h.bank.ImportBankTransactions(r.Context(), BankImportInput{AccountID: payload.AccountID, Rows: payload.Rows, AutoCreateRelated: payload.AutoCreateRelated, OperatorID: userID})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": bankErrorMessage(err, "导入失败")})
		return
	}
	out(w, map[string]any{"code": 0, "data": result})
}

func (h Handler) importBankReconciliation(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.uid(r)
	if !ok {
		out(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if h.bank == nil {
		out(w, map[string]any{"code": 1, "msg": "银行流水服务未配置"})
		return
	}
	var payload struct {
		AccountID   int64            `json:"account_id"`
		Period      string           `json:"period"`
		BankBalance string           `json:"bank_balance"`
		Rows        []map[string]any `json:"rows"`
	}
	if err := decodeBankImportRequest(r, &payload); err != nil {
		out(w, map[string]any{"code": 1, "msg": err.Error()})
		return
	}
	if payload.AccountID < 1 {
		out(w, map[string]any{"code": 1, "msg": "缺少资金账户"})
		return
	}
	if strings.TrimSpace(payload.Period) == "" {
		out(w, map[string]any{"code": 1, "msg": "缺少对账期间"})
		return
	}
	if len(payload.Rows) == 0 {
		out(w, map[string]any{"code": 1, "msg": "缺少对账流水数据"})
		return
	}
	result, err := h.bank.ImportBankReconciliation(r.Context(), ReconciliationImportInput{AccountID: payload.AccountID, Period: strings.TrimSpace(payload.Period), BankBalance: strings.TrimSpace(payload.BankBalance), Rows: payload.Rows, OperatorID: userID})
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": bankErrorMessage(err, "导入失败")})
		return
	}
	out(w, map[string]any{"code": 0, "data": result})
}

func (h Handler) compareBankReconciliation(w http.ResponseWriter, r *http.Request) {
	if !h.documentLoggedIn(w, r) {
		return
	}
	if h.bank == nil {
		out(w, map[string]any{"code": 1, "msg": "银行流水服务未配置"})
		return
	}
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		out(w, map[string]any{"code": 1, "msg": "对账记录不存在"})
		return
	}
	data, err := h.bank.GetBankReconciliation(r.Context(), id)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": bankErrorMessage(err, "对账记录不存在")})
		return
	}
	out(w, map[string]any{"code": 0, "data": data})
}

func decodeBankImportRequest(r *http.Request, destination any) error {
	if strings.Contains(r.Header.Get("Content-Type"), "application/json") {
		if err := json.NewDecoder(r.Body).Decode(destination); err != nil {
			return errors.New("无效的JSON数据")
		}
		return nil
	}
	if err := r.ParseMultipartForm(32 << 20); err != nil {
		return errors.New("导入文件解析失败")
	}
	file, _, err := r.FormFile("file")
	if err != nil {
		return errors.New("请选择导入文件")
	}
	rows, err := bankCSVRows(file)
	if err != nil {
		return err
	}
	accountID, accountErr := strconv.ParseInt(strings.TrimSpace(r.FormValue("account_id")), 10, 64)
	if accountErr != nil {
		accountID = 0
	}
	data, err := json.Marshal(map[string]any{"account_id": accountID, "period": r.FormValue("period"), "bank_balance": r.FormValue("bank_balance"), "auto_create_related": r.FormValue("auto_create_related") == "1" || strings.EqualFold(r.FormValue("auto_create_related"), "true"), "rows": rows})
	if err != nil {
		return errors.New("导入文件解析失败")
	}
	if err = json.Unmarshal(data, destination); err != nil {
		return errors.New("导入文件解析失败")
	}
	return nil
}

func bankCSVRows(reader io.Reader) ([]map[string]any, error) {
	rows, err := csv.NewReader(reader).ReadAll()
	if err != nil || len(rows) < 2 {
		return nil, errors.New("导入文件没有有效数据")
	}
	headers := rows[0]
	headers[0] = strings.TrimPrefix(headers[0], "\ufeff")
	output := make([]map[string]any, 0, len(rows)-1)
	for _, source := range rows[1:] {
		item := map[string]any{}
		for index, header := range headers {
			if index < len(source) && strings.TrimSpace(header) != "" {
				item[strings.TrimSpace(header)] = strings.TrimSpace(source[index])
			}
		}
		if len(item) > 0 {
			output = append(output, item)
		}
	}
	if len(output) == 0 {
		return nil, errors.New("导入文件没有有效数据")
	}
	return output, nil
}

func bankErrorMessage(err error, fallback string) string {
	if errors.Is(err, ErrBankReconciliationNotFound) {
		return "对账记录不存在"
	}
	message := strings.TrimSpace(err.Error())
	if message != "" {
		return message
	}
	return fallback
}
