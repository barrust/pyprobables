"""utility functions"""

import functools
import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import md5
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from probables.constants import UINT64_T_MAX
from probables.hashes import KeyT


@contextmanager
def NamedTemporaryFile(  # noqa: N802
    dir: str | None = None, suffix: str | None = None, delete: bool = True
) -> Iterator[SimpleNamespace]:
    """Like tempfile.NamedTemporaryFile, but the file is already closed; Windows cannot open it by name otherwise

    Replace with tempfile.NamedTemporaryFile(delete_on_close=False) once Python 3.12 is the minimum"""
    file_descriptor, name = tempfile.mkstemp(dir=dir, suffix=suffix)
    os.close(file_descriptor)
    try:
        yield SimpleNamespace(name=name)
    finally:
        if delete:
            os.remove(name)


def calc_file_md5(filename: str | Path) -> str:
    """calc the md5 of a file"""
    with open(filename, "rb") as filepointer:
        res = filepointer.read()
    return md5(res).hexdigest()


def fixed_cuckoo_seed():
    """A patcher that gives every new cuckoo filter seed 0, the bucket layout without a seed, so tests that
    depend on where keys land, or on export bytes, are repeatable"""
    return mock.patch("probables.cuckoo.cuckoo.secrets.randbits", return_value=0)


def different_hash(key: KeyT, depth: int) -> list[int]:
    """the default fnv-1a hashing routine, but different"""

    def __fnv_1a(key: KeyT) -> int:
        """64 bit fnv-1a hash"""
        hval = 14695981039346656074  # made minor change
        fnv_64_prime = 1099511628211
        tmp = list(key) if not isinstance(key, str) else list(map(ord, key))
        for t_str in tmp:
            hval ^= t_str
            hval *= fnv_64_prime
            hval &= UINT64_T_MAX
        return hval

    res = []
    for _ in range(depth):
        res.append(__fnv_1a(key))
    return res


def _version_tuple(version: str) -> tuple[int, ...]:
    """the release numbers of a version, ignoring any suffix: 0.8.0rc1 -> (0, 8, 0), so a release candidate
    counts as the release"""
    match = re.match(r"\d+(\.\d+)*", version)
    return tuple(int(part) for part in match.group().split(".")) if match else ()


def fail_after(version: str):
    """Decorator for tests of deprecated features: the test fails once probables reaches `version`,
    so the deprecated feature (and its test) must be removed by then

    Args:
        version (str): The version in which the deprecated feature must be removed"""

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            from probables import __version__  # pylint: disable=import-outside-toplevel

            if _version_tuple(__version__) >= _version_tuple(version):
                raise AssertionError(
                    f"{func.__name__} tests a deprecated feature that must be removed in version {version}; "
                    f"probables is version {__version__}"
                )
            return func(*args, **kwargs)

        return wrapper

    return decorator
