package auth

import "testing"

func TestFilterMenuTreeKeepsAuthorizedLeavesAndTheirAncestors(t *testing.T) {
	menus := []MenuNode{
		{ID: 1, Title: "系统管理", Sort: 1},
		{ID: 2, ParentID: 1, Title: "角色", Permission: "view_role", Sort: 1},
		{ID: 3, ParentID: 1, Title: "菜单", Permission: "view_menu", Sort: 2},
		{ID: 4, Title: "客户", Permission: "customer.view_customer", Sort: 2},
	}
	result := FilterMenuTree(menus, NewPermissionSet([]string{"user.view_role"}, false))
	if len(result) != 1 || result[0].ID != 1 || len(result[0].Children) != 1 || result[0].Children[0].ID != 2 {
		t.Fatalf("expected only the authorized branch, got %#v", result)
	}
}

func TestFilterMenuTreeIncludesAllEnabledMenusForSuperuser(t *testing.T) {
	menus := []MenuNode{{ID: 1, Title: "系统", Sort: 2}, {ID: 2, Title: "客户", Sort: 1}}
	result := FilterMenuTree(menus, NewPermissionSet(nil, true))
	if len(result) != 2 || result[0].ID != 2 || result[1].ID != 1 {
		t.Fatalf("expected sorted superuser menu tree, got %#v", result)
	}
}
