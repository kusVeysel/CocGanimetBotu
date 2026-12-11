import pytest


def pytest_addoption(parser):
    parser.addoption("--device", action="store_true", help="gercek emulator gerektiren testleri de calistir")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--device"):
        return
    skip = pytest.mark.skip(reason="--device verilmedi")
    for item in items:
        if "device" in item.keywords:
            item.add_marker(skip)
