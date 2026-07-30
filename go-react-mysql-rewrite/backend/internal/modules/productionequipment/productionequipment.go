package productionequipment

import "context"

type Equipment struct {
	ID                  int64  `json:"id"`
	Name                string `json:"name"`
	Code                string `json:"code"`
	Model               string `json:"model"`
	Manufacturer        string `json:"manufacturer"`
	Location            string `json:"location"`
	Status              int    `json:"status"`
	ResponsiblePersonID int64  `json:"responsible_person_id"`
	MaintenanceCycle    int    `json:"maintenance_cycle"`
	Description         string `json:"description"`
}
type Input = Equipment
type Store interface {
	List(context.Context) ([]Equipment, error)
	Create(context.Context, Input) (int64, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
