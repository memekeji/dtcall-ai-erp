# Public source fixtures

These are synthetic, offline-only HTML samples derived from the public field
structure of official filing, tender, and recruitment pages. They contain no
copied account data, credentials, restricted responses, or production records.

The samples preserve the fields needed by the parsers:

- `registry.html`: enterprise identity and public registration fields.
- `icp.html`: filing subject, filing number, and domain fields.
- `tender.html`: project, purchaser, winning bidder, amount, date, and public contact.
- `recruitment.html`: job title, salary, education, experience, region, and public contact.
- `restricted.html`: a login/CAPTCHA response that must never parse as an empty result.
- `restricted_access.html`: a minimal English access-restriction response.
- `empty.html`: a lawful public page with no tender or recruitment record.
