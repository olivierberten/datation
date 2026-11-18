"""With every calendar library installed (``DATATION_ALL_EXTRAS=1``), a module
of the ``calendars`` extra that fails to import stops the run.

A test that skips on a missing module also skips on one that is installed but
broken, and the suite stays green over code that cannot run. Where the extra is
meant to be there, a module that does not import is an error, not a skip.
"""

import importlib
import os

import pytest

#: The modules of the ``calendars`` extra. Tests that need one skip when it
#: cannot be imported.
OPTIONAL_MODULES = ("convertdate", "ephem", "icu", "uposatha", "lunar_python")


def pytest_sessionstart(session):
    if os.environ.get("DATATION_ALL_EXTRAS") != "1":
        return
    broken = []
    for name in OPTIONAL_MODULES:
        try:
            importlib.import_module(name)
        except Exception as exc:  # an installed module can fail in any way
            broken.append(f"{name}: {type(exc).__name__}: {exc}")
    if broken:
        pytest.exit("DATATION_ALL_EXTRAS=1 but optional modules do not import:\n  " + "\n  ".join(broken), 1)
