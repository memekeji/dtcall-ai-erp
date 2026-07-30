package inventoryitem

import (
	"context"
	"errors"
)

var ErrNotFound = errors.New("not found")

type Item struct {
	ID             int64   `json:"id"`
	CategoryID     int64   `json:"category_id"`
	Name           string  `json:"name"`
	Code           string  `json:"code"`
	CategoryName   string  `json:"category_name"`
	Specification  string  `json:"specification"`
	Unit           string  `json:"unit"`
	Weight         float64 `json:"weight"`
	Length         float64 `json:"length"`
	Width          float64 `json:"width"`
	Height         float64 `json:"height"`
	Volume         float64 `json:"volume"`
	QRCode         string  `json:"qr_code"`
	StandardCost   float64 `json:"standard_cost"`
	AverageCost    float64 `json:"average_cost"`
	LatestCost     float64 `json:"latest_cost"`
	RetailPrice    float64 `json:"retail_price"`
	WholesalePrice float64 `json:"wholesale_price"`
	MinStock       float64 `json:"min_stock"`
	MaxStock       float64 `json:"max_stock"`
	ReorderPoint   float64 `json:"reorder_point"`
	SafetyStock    float64 `json:"safety_stock"`
	ShelfLife      int     `json:"shelf_life"`
	Barcode        string  `json:"barcode"`
	Image          string  `json:"image"`
	Description    string  `json:"description"`
	Status         int     `json:"status"`
	StatusDisplay  string  `json:"status_display"`
}
type Input struct {
	Name           string  `json:"name"`
	Code           string  `json:"code"`
	CategoryID     int64   `json:"category_id"`
	Specification  string  `json:"specification"`
	Unit           string  `json:"unit"`
	Weight         float64 `json:"weight"`
	Length         float64 `json:"length"`
	Width          float64 `json:"width"`
	Height         float64 `json:"height"`
	Volume         float64 `json:"volume"`
	QRCode         string  `json:"qr_code"`
	StandardCost   float64 `json:"standard_cost"`
	AverageCost    float64 `json:"average_cost"`
	LatestCost     float64 `json:"latest_cost"`
	RetailPrice    float64 `json:"retail_price"`
	WholesalePrice float64 `json:"wholesale_price"`
	MinStock       float64 `json:"min_stock"`
	MaxStock       float64 `json:"max_stock"`
	ReorderPoint   float64 `json:"reorder_point"`
	SafetyStock    float64 `json:"safety_stock"`
	ShelfLife      int     `json:"shelf_life"`
	Barcode        string  `json:"barcode"`
	Image          string  `json:"image"`
	Description    string  `json:"description"`
	Status         int     `json:"status"`
}
type Store interface {
	List(context.Context) ([]Item, error)
	Get(context.Context, int64) (Item, error)
	Create(context.Context, Input) (Item, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
