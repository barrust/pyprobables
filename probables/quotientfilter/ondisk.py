"""Quotient filters kept in a file
License: MIT
Author: Tyler Barrus (barrust@gmail.com)

The file is an export (a header, then the slots; see `_slots`), memory-mapped and changed in place
"""

import os
import sys
from io import IOBase
from mmap import mmap
from pathlib import Path

from probables.exceptions import NotSupportedError
from probables.hashes import SimpleHashT
from probables.quotientfilter._slots import Slots
from probables.quotientfilter.countingquotientfilter import CountingQuotientFilter
from probables.quotientfilter.quotientfilter import _HEADER, QuotientFilter, _export
from probables.utilities import BytesLike, is_valid_file, resolve_path


class _Closed:
    """Stands in for the slots of a closed filter: using them raises ValueError, as a closed file does"""

    __slots__ = ("_name",)

    def __init__(self, name: str):
        self._name = name

    def __getattr__(self, attr: str):
        raise ValueError(f"{self._name}: the filter is closed")


class _OnDisk:
    """The file handling shared by the on-disk quotient filters

    The slots of the filter are a view of the memory-mapped file after its header. A change to the elements updates
    the header in place; a resize (which makes new slots) rewrites the file at its new size and maps it again. Once
    closed, the filter cannot be used."""

    __slots__ = ()

    def _open(self, parent, filepath, quotient, auto_expand, hash_function) -> None:
        """Load the filter in a non-empty file (never overwriting it), or create a new one there"""
        if sys.byteorder != "little":  # pragma: no cover - the file is little-endian
            raise NotSupportedError(f"{self.__class__.__name__}: needs a little-endian machine")
        self._filepath = resolve_path(filepath)
        self._file = self._map = self._mapped = None
        if is_valid_file(self._filepath) and os.path.getsize(self._filepath) > 0:
            parent.__init__(self, filepath=self._filepath, hash_function=hash_function)
            self._map_file()
        else:
            parent.__init__(self, quotient, auto_expand=auto_expand, hash_function=hash_function)
            self._rewrite()

    def __del__(self) -> None:
        """Close the file if the filter was not closed"""
        self.close()

    def __enter__(self):
        """Use the filter in a `with` statement; it is closed when the block ends"""
        return self

    def __exit__(self, *args, **kwargs) -> None:
        """Close the filter when the `with` block ends, even after an exception"""
        self.close()

    @property
    def filepath(self) -> Path:
        """Path: The file that holds the filter"""
        return self._filepath

    def close(self) -> None:
        """Write the filter to its file and release the file; using the filter after this raises ValueError"""
        if getattr(self, "_map", None) is None:  # closed, or __init__ failed before mapping the file
            return
        self._slots = _Closed(self.__class__.__name__)  # drop the views of the mapping before it closes
        self._unmap()

    def export(self, file: Path | str | IOBase | mmap) -> None:
        """Export the filter to another file, or to a file object

        Args:
            file (str | Path | IOBase | mmap): Where to write it; the filter's own file is already up to date"""
        if self._map is None:
            raise ValueError(f"{self.__class__.__name__}: the filter is closed")
        if not isinstance(file, IOBase | mmap) and resolve_path(file) == self._filepath:
            self._map.flush()
            return
        _export(self, file)

    @classmethod
    def frombytes(cls, b: BytesLike, *, hash_function: SimpleHashT | None = None):
        """Not supported: load the bytes with the in-memory class, then export them to a file"""
        raise NotSupportedError(f"{cls.__name__}: load the bytes with the in-memory class and export them to a file")

    def _changed(self) -> None:
        """Record a change: the header, or the whole file if the slots were replaced (a resize)"""
        if self._slots is not self._mapped:
            self._rewrite()
        else:
            self._map[: _HEADER.size] = self._header()

    def _rewrite(self) -> None:
        """Write the whole filter to its file and map it"""
        data = self._header() + self._slots.tobytes()
        self._unmap()
        with open(self._filepath, "wb") as filepointer:
            filepointer.write(data)
        self._map_file()

    def _map_file(self) -> None:
        """Map the file and use its slots"""
        self._file = open(self._filepath, "r+b")  # noqa: SIM115
        self._map = mmap(self._file.fileno(), 0)
        self._mapped = Slots(self._q, self._r, memoryview(self._map)[_HEADER.size :])
        self._slots = self._mapped

    def _unmap(self) -> None:
        """Release the mapping (the views of it first) and the file"""
        self._mapped = None  # the slots must not hold views of the mapping when it closes
        if self._map is not None:
            self._map.flush()
            self._map.close()
            self._map = None
        if self._file is not None:
            self._file.close()
            self._file = None


class QuotientFilterOnDisk(_OnDisk, QuotientFilter):
    """A quotient filter kept in a file, which is changed in place

    Args:
        filepath (str | Path): The file; a non-empty file is loaded (it is never overwritten), otherwise a new filter
            is created there
        quotient (int): The number of quotient bits of a new filter, from 3 to 31
        auto_expand (bool): Double the filter when it reaches `max_load_factor` (this rewrites the file)
        hash_function (function): Hashing strategy function to use `hf(key, seed)`; see `QuotientFilter`
    Raises:
        QuotientFilterError: When the quotient is invalid
        InitializationError: When the file is not a valid export
    Note:
        The filter keeps its file open: use it in a `with` statement, or call `close()`, to release the file; a
        closed filter cannot be used
    Note:
        The file is the same as `QuotientFilter.export()` writes, so either class can load it"""

    __slots__ = ("_filepath", "_file", "_map", "_mapped")

    def __init__(
        self,
        filepath: str | Path,
        quotient: int = 20,
        *,
        auto_expand: bool = True,
        hash_function: SimpleHashT | None = None,
    ):
        self._open(QuotientFilter, filepath, quotient, auto_expand, hash_function)


class CountingQuotientFilterOnDisk(_OnDisk, CountingQuotientFilter):
    """A counting quotient filter kept in a file, which is changed in place

    Args:
        filepath (str | Path): The file; a non-empty file is loaded (it is never overwritten), otherwise a new filter
            is created there
        quotient (int): The number of quotient bits of a new filter, from 3 to 30
        auto_expand (bool): Double the filter when it reaches `max_load_factor` (this rewrites the file)
        hash_function (function): Hashing strategy function to use `hf(key, seed)`; see `CountingQuotientFilter`
    Raises:
        QuotientFilterError: When the quotient is invalid
        InitializationError: When the file is not a valid export
    Note:
        The filter keeps its file open: use it in a `with` statement, or call `close()`, to release the file; a
        closed filter cannot be used
    Note:
        The file is the same as `CountingQuotientFilter.export()` writes, so either class can load it"""

    __slots__ = ("_filepath", "_file", "_map", "_mapped")

    def __init__(
        self,
        filepath: str | Path,
        quotient: int = 20,
        *,
        auto_expand: bool = True,
        hash_function: SimpleHashT | None = None,
    ):
        self._open(CountingQuotientFilter, filepath, quotient, auto_expand, hash_function)
