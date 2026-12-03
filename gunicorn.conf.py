# Panels with their own --config can call this function from their existing hooks.
from dtcall.gunicorn_hooks import prepare_database as on_starting


on_reload = on_starting
