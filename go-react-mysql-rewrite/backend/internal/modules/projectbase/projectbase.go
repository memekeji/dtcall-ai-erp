package projectbase

import (
	"context"
	"database/sql"
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

type BaseItem struct {
	ID                      int64 `json:"id"`
	Name, Code, Description string
	HourlyRate              string `json:"hourly_rate,omitempty"`
	SortOrder               int    `json:"sort_order"`
	IsActive                bool   `json:"is_active"`
}
type BaseInput struct {
	Name        string `json:"name"`
	Code        string `json:"code"`
	Description string `json:"description"`
	HourlyRate  string `json:"hourly_rate"`
	SortOrder   int    `json:"sort_order"`
	IsActive    *bool  `json:"is_active"`
}
type Store interface {
	List(context.Context, string) ([]BaseItem, error)
	Create(context.Context, string, BaseInput) (BaseItem, error)
	Update(context.Context, string, int64, BaseInput) (BaseItem, error)
	Delete(context.Context, string, int64) error
}
type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }
func (h Handler) Register(mux *http.ServeMux) {
	for _, kind := range []string{"category", "stage", "worktype"} {
		mux.HandleFunc("GET /project/"+kind+"/", h.list)
		mux.HandleFunc("GET /project/"+kind+"/datalist/", h.list)
		mux.HandleFunc("POST /project/"+kind+"/add/", h.create)
		mux.HandleFunc("POST /project/"+kind+"/edit/{id}/", h.update)
		mux.HandleFunc("POST /project/"+kind+"/delete/{id}/", h.delete)
	}
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	kind := baseKind(r.URL.Path)
	items, err := h.store.List(r.Context(), kind)
	if err != nil {
		reply(w, 1, "获取基础数据失败", []BaseItem{})
		return
	}
	reply(w, 0, "success", items)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	h.mutate(w, r, func(kind string, in BaseInput) (BaseItem, error) { return h.store.Create(r.Context(), kind, in) })
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		reply(w, 1, "参数无效", nil)
		return
	}
	h.mutate(w, r, func(kind string, in BaseInput) (BaseItem, error) { return h.store.Update(r.Context(), kind, id, in) })
}
func (h Handler) mutate(w http.ResponseWriter, r *http.Request, fn func(string, BaseInput) (BaseItem, error)) {
	var in BaseInput
	if json.NewDecoder(r.Body).Decode(&in) != nil || strings.TrimSpace(in.Name) == "" || strings.TrimSpace(in.Code) == "" {
		reply(w, 1, "名称和编码不能为空", nil)
		return
	}
	in.Name, in.Code = strings.TrimSpace(in.Name), strings.TrimSpace(in.Code)
	if in.IsActive == nil {
		value := true
		in.IsActive = &value
	}
	item, err := fn(baseKind(r.URL.Path), in)
	if err != nil {
		reply(w, 1, "保存基础数据失败", nil)
		return
	}
	reply(w, 0, "保存成功", item)
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 || h.store.Delete(r.Context(), baseKind(r.URL.Path), id) != nil {
		reply(w, 1, "删除失败", nil)
		return
	}
	reply(w, 0, "删除成功", nil)
}
func baseKind(path string) string {
	parts := strings.Split(strings.Trim(path, "/"), "/")
	for _, part := range parts {
		if part == "category" || part == "stage" || part == "worktype" {
			return part
		}
	}
	return "category"
}
func reply(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, kind string) ([]BaseItem, error) {
	table := baseTable(kind)
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,code,description,"+rateColumn(kind)+",sort_order,is_active FROM "+table+" WHERE is_active=1 ORDER BY sort_order,name")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []BaseItem{}
	for rows.Next() {
		var item BaseItem
		if err := rows.Scan(&item.ID, &item.Name, &item.Code, &item.Description, &item.HourlyRate, &item.SortOrder, &item.IsActive); err != nil {
			return nil, err
		}
		out = append(out, item)
	}
	return out, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, kind string, in BaseInput) (BaseItem, error) {
	table := baseTable(kind)
	rate := in.HourlyRate
	var result sql.Result
	var err error
	if kind == "worktype" {
		result, err = s.db.ExecContext(ctx, "INSERT INTO "+table+" (name,code,description,hourly_rate,sort_order,is_active) VALUES(?,?,?,?,?,?)", in.Name, in.Code, in.Description, rate, in.SortOrder, *in.IsActive)
	} else {
		result, err = s.db.ExecContext(ctx, "INSERT INTO "+table+" (name,code,description,sort_order,is_active) VALUES(?,?,?,?,?)", in.Name, in.Code, in.Description, in.SortOrder, *in.IsActive)
	}
	if err != nil {
		return BaseItem{}, err
	}
	id, _ := result.LastInsertId()
	return s.get(ctx, kind, id)
}
func (s MySQLStore) Update(ctx context.Context, kind string, id int64, in BaseInput) (BaseItem, error) {
	table := baseTable(kind)
	var result sql.Result
	var err error
	if kind == "worktype" {
		result, err = s.db.ExecContext(ctx, "UPDATE "+table+" SET name=?,code=?,description=?,hourly_rate=?,sort_order=?,is_active=? WHERE id=?", in.Name, in.Code, in.Description, in.HourlyRate, in.SortOrder, *in.IsActive, id)
	} else {
		result, err = s.db.ExecContext(ctx, "UPDATE "+table+" SET name=?,code=?,description=?,sort_order=?,is_active=? WHERE id=?", in.Name, in.Code, in.Description, in.SortOrder, *in.IsActive, id)
	}
	if err != nil {
		return BaseItem{}, err
	}
	n, _ := result.RowsAffected()
	if n == 0 {
		return BaseItem{}, sql.ErrNoRows
	}
	return s.get(ctx, kind, id)
}
func (s MySQLStore) Delete(ctx context.Context, kind string, id int64) error {
	_, err := s.db.ExecContext(ctx, "UPDATE "+baseTable(kind)+" SET is_active=0 WHERE id=?", id)
	return err
}
func (s MySQLStore) get(ctx context.Context, kind string, id int64) (BaseItem, error) {
	var v BaseItem
	err := s.db.QueryRowContext(ctx, "SELECT id,name,code,description,"+rateColumn(kind)+",sort_order,is_active FROM "+baseTable(kind)+" WHERE id=?", id).Scan(&v.ID, &v.Name, &v.Code, &v.Description, &v.HourlyRate, &v.SortOrder, &v.IsActive)
	return v, err
}
func baseTable(kind string) string {
	switch kind {
	case "stage":
		return "basedata_project_stage"
	case "worktype":
		return "basedata_work_type"
	default:
		return "basedata_project_category"
	}
}
func rateColumn(kind string) string {
	if kind == "worktype" {
		return "COALESCE(CAST(hourly_rate AS CHAR),'')"
	}
	return "''"
}
