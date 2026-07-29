package inventorywarehouse

import (
	"context"
	"errors"
)

var (
	ErrNotFound     = errors.New("inventory warehouse not found")
	ErrHasInventory = errors.New("inventory warehouse has inventory")
)

type Warehouse struct {
	ID            int64   `json:"id"`
	Name          string  `json:"name"`
	Code          string  `json:"code"`
	WarehouseType string  `json:"warehouse_type"`
	Address       string  `json:"address"`
	ManagerID     int64   `json:"manager_id"`
	ManagerName   string  `json:"manager"`
	Phone         string  `json:"phone"`
	Email         string  `json:"email"`
	Capacity      float64 `json:"capacity"`
	UsedCapacity  float64 `json:"used_capacity"`
	Status        int     `json:"status"`
	StatusDisplay string  `json:"status_display"`
	IsDefault     bool    `json:"is_default"`
	UsageRate     float64 `json:"usage_rate"`
	Remark        string  `json:"remark"`
	CreateTime    string  `json:"create_time"`
}

type Input struct {
	Name, Code, WarehouseType, Address, Phone, Email, Remark string
	ManagerID                                                int64
	Capacity                                                 float64
	Status                                                   int
	IsDefault                                                bool
}

type Store interface {
	List(context.Context) ([]Warehouse, error)
	Get(context.Context, int64) (Warehouse, error)
	Create(context.Context, Input) (Warehouse, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
