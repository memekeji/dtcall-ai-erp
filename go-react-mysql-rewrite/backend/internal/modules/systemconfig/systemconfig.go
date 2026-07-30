package systemconfig

import "context"

type Config struct {
	ID          int64  `json:"id"`
	Key         string `json:"key"`
	Value       string `json:"value"`
	Description string `json:"description"`
	Active      bool   `json:"is_active"`
}
type Input struct {
	ID                      int64
	Key, Value, Description string
	Active                  bool
}
type Store interface {
	List(context.Context) ([]Config, error)
	Save(context.Context, Input) (Config, error)
	UpdateValue(context.Context, string, string) (Config, error)
	SetActive(context.Context, string, bool) (Config, error)
}
