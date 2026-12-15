from contextlib import contextmanager
from contextvars import ContextVar


_test_data_generation = ContextVar('test_data_generation', default=False)


def is_test_data_generation():
    return _test_data_generation.get()


@contextmanager
def test_data_generation():
    token = _test_data_generation.set(True)
    try:
        yield
    finally:
        _test_data_generation.reset(token)
