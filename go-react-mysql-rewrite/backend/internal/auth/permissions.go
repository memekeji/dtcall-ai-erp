package auth

import "strings"

type PermissionSet struct {
	isSuperuser bool
	codes       map[string]struct{}
}

func NewPermissionSet(codes []string, isSuperuser bool) PermissionSet {
	set := PermissionSet{isSuperuser: isSuperuser, codes: make(map[string]struct{}, len(codes))}
	for _, code := range codes {
		code = strings.TrimSpace(code)
		if code != "" {
			set.codes[code] = struct{}{}
		}
	}
	return set
}

func (set PermissionSet) Allows(code string) bool {
	if set.isSuperuser {
		return true
	}
	if _, ok := set.codes["*"]; ok {
		return true
	}
	code = strings.TrimSpace(code)
	if code == "" {
		return false
	}
	if _, ok := set.codes[code]; ok {
		return true
	}
	if !strings.Contains(code, ".") {
		_, ok := set.codes["user."+code]
		return ok
	}
	return false
}

func (set PermissionSet) AllowsAny(codes ...string) bool {
	for _, code := range codes {
		if set.Allows(code) {
			return true
		}
	}
	return false
}

func (set PermissionSet) AllowsAll(codes ...string) bool {
	for _, code := range codes {
		if !set.Allows(code) {
			return false
		}
	}
	return true
}
