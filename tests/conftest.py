from pathlib import Path
import pytest

from sravnenie.readers import read_workbook
from sravnenie.resources import example_paths


@pytest.fixture(scope="session")
def example_books():
    return tuple(read_workbook(path) for path in example_paths())
