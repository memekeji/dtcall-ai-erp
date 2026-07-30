# Schema Map

Each module must get a dedicated schema map before implementation begins.

Required sections per module:

1. Django source files
2. Django model classes
3. Existing migrations
4. MySQL target tables
5. Field conversion notes
6. Index and constraint conversion
7. Many-to-many table handling
8. Data import order
9. Known compatibility risks
10. Verification evidence

The generated inventory in `../docs/inventory/models.json` is the source list for ensuring every active Django model class is mapped.

