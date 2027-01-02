"""Utility Functions"""

import functools
import math
import mmap
import string
import warnings
from array import array
from collections.abc import Callable
from io import IOBase
from pathlib import Path
from struct import Struct
from typing import Any, Literal, TypeVar

# The bytes-like types the `frombytes` loaders accept. This replaces
# `collections.abc.ByteString`, deprecated since Python 3.12 and removed in 3.17.
BytesLike = bytes | bytearray | memoryview


def byte_view(data: BytesLike) -> BytesLike:
    """BytesLike: `data`, with a memoryview of any format (such as `memoryview(...).cast("i")`) viewed as bytes,
    so lengths, offsets and slices count bytes"""
    if isinstance(data, memoryview) and (data.format != "B" or data.ndim != 1):
        return data.cast("B")
    return data


_FuncT = TypeVar("_FuncT", bound=Callable[..., Any])


def deprecated(removed_in: str, message: str = "") -> Callable[[_FuncT], _FuncT]:
    """Decorator to mark a function, method, or property as deprecated; every call issues a
    `DeprecationWarning` that says when it will be removed. Pair it with `fail_after` (in the tests) so the
    tests fail if it is not removed by that version.

    Args:
        removed_in (str): The version in which it will be removed
        message (str): What to use instead
    Note:
        For a property, put `@deprecated` below `@property`"""

    def decorator(func: _FuncT) -> _FuncT:
        msg = f"{func.__qualname__} is deprecated and will be removed in {removed_in}"
        if message:
            msg = f"{msg}; {message}"

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            warnings.warn(msg, DeprecationWarning, stacklevel=2)
            return func(*args, **kwargs)

        return wrapper  # type: ignore

    return decorator


def is_hex_string(hex_string: str | None) -> bool:
    """check if the passed in string is really hex"""
    if hex_string is None:
        return False
    return all(c in string.hexdigits for c in hex_string)


def is_valid_file(filepath: str | Path | None) -> bool:
    """bool: True if `filepath` is a regular file that is not empty; no export is empty, and a directory
    cannot be loaded"""
    if filepath is None:
        return False
    path = Path(filepath).expanduser()
    return path.is_file() and path.stat().st_size > 0


def resolve_path(filepath: str | Path) -> Path:
    """fully resolve the path by expanding user and resolving"""
    return Path(filepath).expanduser().resolve()


def get_x_bits(num: int, max_bits: int, num_bits: int, right_bits: bool = True) -> int:
    """ensure the correct bits are pulled from num"""
    if right_bits:
        return num & (2**num_bits - 1)
    return ((1 << num_bits) - 1) & (num >> (max_bits - num_bits))


class MMap:
    """Simplified mmap.mmap class"""

    __slots__ = ("__p", "__f", "__m", "_closed")

    def __init__(self, path: Path | str):
        self.__p = Path(path)
        self.__f = self.path.open("rb")  # noqa: SIM115
        try:
            self.__m = mmap.mmap(self.__f.fileno(), 0, access=mmap.ACCESS_READ)
        except (OSError, ValueError):  # e.g. an empty file; do not leave the file open
            self.__f.close()
            raise
        self._closed = False

    def __enter__(self) -> mmap.mmap:
        return self.__m

    def __exit__(self, *args, **kwargs) -> None:
        if self.__m and not self.map.closed:
            self.map.close()
        if self.__f:
            self.__f.close()
        self._closed = True

    @property
    def closed(self) -> bool:
        """bool: True if the MMap is closed"""
        return self._closed

    @property
    def map(self) -> mmap.mmap:
        """mmap.mmap: The memory map"""
        return self.__m

    @property
    def path(self) -> Path:
        """Path: The path to the memory-mapped file"""
        return self.__p

    def close(self) -> None:
        """Close the MMap class including cleaning up open files, etc"""
        self.__exit__()

    def seek(self, pos: int, whence: Literal[0, 1, 2]) -> None:
        """Implement a method to seek on top of the MMap class"""
        self.__m.seek(pos, whence)

    def read(self, n: int = -1) -> bytes:
        """Implement a method to read from the file on top of the MMap class"""
        return self.__m.read(n)


class Bitarray:
    """Simplified, pure python bitarray implementation using as little memory as possible

    Args:
        size (int): The number of bits in the bitarray
    Returns:
        Bitarray: A bitarray
    Raises:
        TypeError: When size is not an int
        ValueError: When size is less than 1"""

    def __init__(self, size: int):
        if not isinstance(size, int):
            raise TypeError(f"Bitarray size must be an int; {type(size)} was provided")
        if size <= 0:
            raise ValueError(f"Bitarray size must be at least 1; {size} was provided")
        self._size_bytes = math.ceil(size / 8)
        self._bitarray = array("B", [0]) * self._size_bytes
        self._size = size

    @property
    def size_bytes(self) -> int:
        """int: The size of the bitarray in bytes"""
        return self._size_bytes

    @property
    def size(self) -> int:
        """int: The number of bits in the bitarray"""
        return self._size

    @property
    def bitarray(self) -> array:
        """array: The bytes holding the bits"""
        return self._bitarray

    def __getitem__(self, key: int) -> int:
        return self.check_bit(key)

    def __setitem__(self, idx: int, val: int):
        if val < 0 or val > 1:
            raise ValueError("Invalid bit setting; must be 0 or 1")
        if idx < 0 or idx >= self._size:
            raise IndexError(f"Bitarray index outside of range; index {idx} was provided")
        b = idx // 8
        if val == 1:
            self._bitarray[b] = self._bitarray[b] | (1 << (idx % 8))
        else:
            self._bitarray[b] = self._bitarray[b] & ~(1 << (idx % 8))

    def check_bit(self, idx: int) -> int:
        """Check if the bit idx is set

        Args:
            idx (int): The index to check
        Returns:
            int: The status of the bit, either 0 or 1"""
        if idx < 0 or idx >= self._size:
            raise IndexError(f"Bitarray index outside of range; index {idx} was provided")
        return 0 if (self._bitarray[idx // 8] & (1 << (idx % 8))) == 0 else 1

    def is_bit_set(self, idx: int) -> bool:
        """Check if the bit idx is set

        Args:
            idx (int): The index to check
        Returns:
            bool: True if the bit is set, otherwise False"""
        return bool(self.check_bit(idx))

    def set_bit(self, idx: int) -> None:
        """Set the bit at idx to 1

        Args:
            idx (int): The index to set"""
        if idx < 0 or idx >= self._size:
            raise IndexError(f"Bitarray index outside of range; index {idx} was provided")
        b = idx // 8
        self._bitarray[b] = self._bitarray[b] | (1 << (idx % 8))

    def clear_bit(self, idx: int) -> None:
        """Set the bit at idx to 0

        Args:
            idx (int): The index to clear"""
        if idx < 0 or idx >= self._size:
            raise IndexError(f"Bitarray index outside of range; index {idx} was provided")
        b = idx // 8
        self._bitarray[b] = self._bitarray[b] & ~(1 << (idx % 8))

    def clear(self):
        """Clear all bits in the bitarray"""
        self._bitarray[:] = array("B", [0]) * self._size_bytes

    def as_string(self):
        """String representation of the bitarray

        Returns:
            str: Bitarray representation as a string"""
        return "".join(str(self.check_bit(x)) for x in range(self._size))

    def num_bits_set(self) -> int:
        """Number of bits set in the bitarray

        Returns:
            int: Number of bits set"""
        return sum(self.check_bit(x) for x in range(self._size))

    _BITARRAY_FOOTER = Struct("Q")
    _BITARRAY_BIN = Struct("B")

    def to_bytes(self) -> bytes:
        """Convert the bitarray to bytes

        Returns:
            bytes: Bitarray representation as bytes"""
        footer = self._BITARRAY_FOOTER.pack(self._size)
        return self._bitarray.tobytes() + footer

    @classmethod
    def from_bytes(cls, data: bytes) -> "Bitarray":
        """Convert bytes to a bitarray

        Args:
            data (bytes): Bytes to convert
        Returns:
            Bitarray: The bitarray
        Raises:
            ValueError: If the data is not a bitarray: its size is not at least 1, or the data is not the
                bytes its size needs plus the 8 byte footer"""
        if len(data) < cls._BITARRAY_FOOTER.size:
            raise ValueError("Bitarray data is too short to hold its size")
        size = cls._BITARRAY_FOOTER.unpack(data[-8:])[0]
        if size < 1 or len(data) - cls._BITARRAY_FOOTER.size != math.ceil(size / 8):
            # check before allocating: the size in the footer could ask for gigabytes
            raise ValueError(f"Bitarray data does not match its size of {size} bits")
        ba = cls.__new__(cls)
        ba._size = size
        ba._size_bytes = len(data) - cls._BITARRAY_FOOTER.size
        ba._bitarray = array("B", data[:-8])
        return ba

    def export(self, file: Path | str | IOBase | mmap.mmap) -> None:
        """Export the bitarray to a file

        Args:
            file (str|Path|IOBase|mmap): The file or filepath to export to"""
        if not isinstance(file, IOBase | mmap.mmap):
            file = resolve_path(file)
            with open(file, "wb") as filepointer:
                self.export(filepointer)
        else:
            file.write(self.to_bytes())
