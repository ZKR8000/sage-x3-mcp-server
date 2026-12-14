import pytest

from sage_x3_mcp.backends.demo import DemoBackend


@pytest.fixture
def demo() -> DemoBackend:
    return DemoBackend()
