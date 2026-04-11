"""Cython build script — compile critical ACP files to binary.

Usage:
    pip install cython setuptools
    python setup_cython.py build_ext --inplace

This compiles .py files to .so (Linux) or .pyd (Windows) binaries.
Customers get compiled binaries — they can't read or modify the source.

After building:
    acp/guard.py          → acp/guard.cpython-312-x86_64-linux-gnu.so
    acp/licensing.py      → acp/licensing.cpython-312-x86_64-linux-gnu.so
    acp/integrity.py      → acp/integrity.cpython-312-x86_64-linux-gnu.so
    acp/controls/swarm.py → acp/controls/swarm.cpython-312-x86_64-linux-gnu.so

The .py source files should be REMOVED from the distribution after compilation.
"""

from setuptools import setup
from Cython.Build import cythonize

# Files to compile to binary (license-critical)
COMPILE_FILES = [
    "acp/guard.py",
    "acp/licensing.py",
    "acp/integrity.py",
    "acp/controls/swarm.py",
]

setup(
    name="acp-sdk-compiled",
    ext_modules=cythonize(
        COMPILE_FILES,
        compiler_directives={
            "language_level": "3",
            "boundscheck": False,
            "wraparound": False,
        },
        # Strip docstrings and annotations from compiled output
        annotate=False,
    ),
)
