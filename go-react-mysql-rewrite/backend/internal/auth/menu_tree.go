package auth

import "sort"

type MenuNode struct {
	ID         int64
	ParentID   int64
	Title      string
	Src        string
	Icon       string
	Permission string
	Sort       int
	Children   []MenuNode
}

func FilterMenuTree(menus []MenuNode, permissions PermissionSet) []MenuNode {
	byParent := make(map[int64][]MenuNode)
	for _, menu := range menus {
		menu.Children = nil
		byParent[menu.ParentID] = append(byParent[menu.ParentID], menu)
	}
	var filter func(int64) []MenuNode
	filter = func(parentID int64) []MenuNode {
		children := byParent[parentID]
		result := make([]MenuNode, 0, len(children))
		for _, menu := range children {
			menu.Children = filter(menu.ID)
			if len(menu.Children) > 0 || permissions.Allows(menu.Permission) {
				result = append(result, menu)
			}
		}
		sort.SliceStable(result, func(i, j int) bool {
			if result[i].Sort == result[j].Sort {
				return result[i].ID < result[j].ID
			}
			return result[i].Sort < result[j].Sort
		})
		return result
	}
	return filter(0)
}
