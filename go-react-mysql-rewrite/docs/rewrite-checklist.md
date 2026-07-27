# Rewrite Checklist

Use this checklist for every migrated module.

## Module Gate

- [ ] Django models mapped to MySQL tables.
- [ ] Existing migrations reviewed for data transformations.
- [ ] Existing URLs and old redirects listed.
- [ ] Existing templates/screens listed.
- [ ] Existing forms and validation rules listed.
- [ ] Existing permissions and menu entries listed.
- [ ] Existing tests reviewed.
- [ ] Data importer preserves IDs and relationships.
- [ ] Go repository tests pass.
- [ ] Go service/API tests pass.
- [ ] React page typecheck/build passes.
- [ ] Browser smoke test passes.
- [ ] Screenshot parity accepted.
- [ ] Data parity accepted.
- [ ] Role/permission parity accepted.
- [ ] Operation log behavior accepted.
- [ ] Module rollback path tested.

## Full-System Gate

- [ ] Backend: `go test ./...`
- [ ] Frontend: `npm run typecheck`
- [ ] Frontend: `npm run build`
- [ ] Inventory: all Django routes mapped.
- [ ] Inventory: all Django templates mapped.
- [ ] Inventory: all Django models mapped.
- [ ] Login compatibility verified.
- [ ] Captcha compatibility verified.
- [ ] Menu tree compatibility verified.
- [ ] Button permission compatibility verified.
- [ ] Data permission compatibility verified.
- [ ] Import/export compatibility verified.
- [ ] File upload/download/preview compatibility verified.
- [ ] OnlyOffice callback compatibility verified.
- [ ] Message and realtime behavior verified.
- [ ] Approval flow behavior verified.
- [ ] AI workflow behavior verified.
- [ ] Repeated regression run completed.
- [ ] Rollback rehearsal completed.

