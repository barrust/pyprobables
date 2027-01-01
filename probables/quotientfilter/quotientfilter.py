"""Quotient Filter, python implementation
License: MIT
Author: Tyler Barrus (barrust@gmail.com)

A rank-and-select quotient filter (Pandey, Bender, Johnson, and Patro, SIGMOD 2017); `_slots` describes its layout
and algorithms
"""

import operator
from collections.abc import Iterator
from io import BytesIO, IOBase
from itertools import pairwise
from mmap import mmap
from pathlib import Path
from struct import Struct

from probables.exceptions import InitializationError, QuotientFilterError
from probables.hashes import KeyT, SimpleHashT, _fmix64, fnv_1a
from probables.quotientfilter._slots import Slots, layout
from probables.utilities import BytesLike, is_valid_file, resolve_path

_HASH_MASK = 0xFFFFFFFF  # the quotient and remainder together use 32 bits of the hash

# An export is this header, then the slots (see `Slots`): magic, version, quotient, remainder, flags, elements added,
# unique elements, slots used, and the maximum load factor, little-endian
_HEADER = Struct("<4sBBBBQQQd")
_VERSION = 1
_AUTO_EXPAND = 1  # the only flag
# the smallest max load factor: a smaller one, from an untrusted export, would double the filter up to its largest
# size on the first add
_MIN_LOAD_FACTOR = 0.1


def _check_quotient(quotient: int, largest: int = 31) -> int:
    """The quotient as an int, if it is an integer from 3 to `largest`"""
    try:
        quotient = operator.index(quotient)
    except TypeError as exc:
        raise QuotientFilterError(
            f"Invalid quotient setting; quotient must be an integer; {quotient!r} was provided"
        ) from exc
    if quotient < 3 or quotient > largest:
        raise QuotientFilterError(
            f"Invalid quotient setting; quotient must be between 3 and {largest}; {quotient} was provided"
        )
    return quotient


def _pack_header(magic: bytes, flt, counts: tuple[int, int, int]) -> bytes:
    """The export header of a quotient filter"""
    flags = _AUTO_EXPAND if flt._auto_resize else 0
    return _HEADER.pack(magic, _VERSION, flt._q, flt._r, flags, *counts, flt._max_load_factor)


def _unpack_header(data, magic: bytes, largest: int, name: str) -> tuple:
    """The quotient, flags, counts, and maximum load factor of an export, after checking its header and length

    Raises:
        InitializationError: When it is not a valid export"""
    if len(data) < _HEADER.size:
        raise InitializationError(f"{name}: invalid byte stream")
    found, version, quotient, remainder, flags, *counts, max_load = _HEADER.unpack_from(data)
    if found != magic or version != _VERSION:
        raise InitializationError(f"{name}: invalid byte stream; not an exported {name}")
    bad_load = not _MIN_LOAD_FACTOR <= max_load <= 1
    if not 3 <= quotient <= largest or remainder != 32 - quotient or flags & ~_AUTO_EXPAND or bad_load:
        raise InitializationError(f"{name}: invalid byte stream; invalid settings")
    if len(data) != _HEADER.size + layout(quotient, remainder)[1]:
        raise InitializationError(f"{name}: invalid byte stream; wrong length for its quotient")
    return quotient, bool(flags & _AUTO_EXPAND), tuple(counts), max_load


def _export(flt, file: Path | str | IOBase | mmap) -> None:
    """Write the filter's export to a path, a file object, or an mmap"""
    if isinstance(file, IOBase | mmap):
        file.write(flt._header())
        file.write(flt._slots.tobytes())
        return
    with open(resolve_path(file), "wb") as filepointer:
        _export(flt, filepointer)


def _read_file(file: Path | str) -> bytes:
    """The bytes of a file (mmap cannot map an empty one, which `_unpack_header` rejects)"""
    return resolve_path(file).read_bytes()


class QuotientFilter:
    """Quotient Filter: a compact set of hashes that answers "probably added" or "definitely not"

    Args:
        quotient (int): The number of quotient bits, from 3 to 31; the filter has 2**quotient slots
        auto_expand (bool): Double the filter when it reaches `max_load_factor`
        filepath (str | Path): An exported filter to load; its quotient, settings, and elements replace `quotient`
            and `auto_expand`
        hash_function (function): Hashing strategy function to use `hf(key, seed)`, called with seed 0;
            its result is mixed (as HyperLogLog does) and the lower 32 bits are used, the values that
            `get_hashes()` returns, the `*_alt` methods take and `key_hash()` computes. The default is the
            64 bit `fnv_1a`
    Returns:
        QuotientFilter: The initialized filter
    Raises:
        QuotientFilterError: When the quotient is invalid
        InitializationError: When `filepath` is missing or is not a valid export
    Note:
        The top `quotient` bits of a hash choose its slot and the other 32 - quotient bits (the remainder) are
        stored, so the filter keeps 32 bits of each hash: the false positive rate is about `elements_added / 2**32`
        and does not change when the filter expands
    Note:
        Each slot takes the remainder plus about 2.25 bits of metadata"""

    _MAGIC = b"PYQF"

    __slots__ = ("_q", "_r", "_size", "_elements_added", "_hash_func", "_max_load_factor", "_auto_resize", "_slots")

    def __init__(
        self,
        quotient: int = 20,
        *,
        auto_expand: bool = True,
        filepath: str | Path | None = None,
        hash_function: SimpleHashT | None = None,
    ):
        self._hash_func: SimpleHashT = fnv_1a if hash_function is None else hash_function  # type: ignore
        self._auto_resize = bool(auto_expand)
        self._max_load_factor = 0.85
        if filepath is not None:
            if not is_valid_file(filepath):
                raise InitializationError(f"{self.__class__.__name__}: failed to load provided file")
            self._parse(_read_file(filepath))
        else:
            self._reset(_check_quotient(quotient))

    def _reset(self, quotient: int, slots: Slots | None = None) -> None:
        """Use the quotient, with these slots or new, empty ones"""
        self._q, self._r = quotient, 32 - quotient
        self._size = 1 << quotient
        self._elements_added = 0
        self._slots = Slots(quotient, self._r) if slots is None else slots

    def __contains__(self, val: KeyT) -> bool:
        """setup the `in` keyword"""
        return self.check(val)

    def __len__(self) -> int:
        """The number of elements in the filter (the same as `elements_added`)"""
        return self._elements_added

    def __bytes__(self) -> bytes:
        """Export the quotient filter to `bytes`"""
        with BytesIO() as filepointer:
            self.export(filepointer)
            return filepointer.getvalue()

    @classmethod
    def frombytes(cls, b: BytesLike, *, hash_function: SimpleHashT | None = None) -> "QuotientFilter":
        """Create a quotient filter from the bytes of `export()`

        Args:
            b (bytes): The exported filter
            hash_function (function): The hash function it was built with
        Raises:
            InitializationError: When the bytes are not a valid export"""
        qf = cls(3, hash_function=hash_function)
        qf._parse(b)
        return qf

    @property
    def quotient(self) -> int:
        """int: The size of the quotient, in bits"""
        return self._q

    @property
    def remainder(self) -> int:
        """int: The size of the remainder, in bits"""
        return self._r

    @property
    def elements_added(self) -> int:
        """int: The number of elements added to the filter"""
        return self._elements_added

    @property
    def size(self) -> int:
        """int: The number of slots in the filter (2**quotient)"""
        return self._size

    @property
    def load_factor(self) -> float:
        """float: The load factor of the filter"""
        return self._elements_added / self._size

    @property
    def auto_expand(self) -> bool:
        """bool: Will the quotient filter automatically expand"""
        return self._auto_resize

    @auto_expand.setter
    def auto_expand(self, val: bool):
        """change the auto expand property"""
        self._auto_resize = bool(val)

    @property
    def max_load_factor(self) -> float:
        """float: The maximum allowed load factor after which auto expanding should occur"""
        return self._max_load_factor

    @max_load_factor.setter
    def max_load_factor(self, val: float):
        """set the maximum load factor"""
        val = float(val)
        if not _MIN_LOAD_FACTOR <= val <= 1:
            raise QuotientFilterError(
                f"Invalid max load factor; it must be from {_MIN_LOAD_FACTOR} to 1; {val} was provided"
            )
        self._max_load_factor = val

    def add(self, key: KeyT) -> None:
        """Add key to the quotient filter

        Args:
            key (str|bytes): The element to add
        Raises:
            QuotientFilterError: Raised when no locations are available in which to insert"""
        self.add_alt(self.key_hash(key))

    def add_alt(self, hash_value: int) -> None:
        """Add the pre-hashed value to the quotient filter

        Args:
            hash_value (int): The element to add
        Raises:
            QuotientFilterError: Raised when no locations are available in which to insert"""
        hash_value &= _HASH_MASK
        quot, rem = hash_value >> self._r, hash_value & ((1 << self._r) - 1)
        expand = self._auto_resize and self.load_factor >= self._max_load_factor
        if expand or self._elements_added == self._size:  # an element already added needs no room
            if self._slots.contains(quot, rem):
                return
            if not expand:
                raise QuotientFilterError("Unable to insert the element due to insufficient space")
            self.resize()
            self.add_alt(hash_value)
            return
        if self._slots.insert(quot, rem):
            self._elements_added += 1
            self._changed()

    def remove(self, key: KeyT) -> None:
        """Remove key from the quotient filter

        Args:
            key (str|bytes): The element to remove
        """
        self.remove_alt(self.key_hash(key))

    def remove_alt(self, hash_value: int) -> None:
        """Remove the pre-hashed value from the quotient filter

        Args:
            hash_value (int): The element to remove
        """
        hash_value &= _HASH_MASK
        quot, rem = hash_value >> self._r, hash_value & ((1 << self._r) - 1)
        if not self._slots.contains(quot, rem):
            return
        self._slots.delete(quot, rem)
        self._elements_added -= 1
        self._changed()

    def check(self, key: KeyT) -> bool:
        """Check to see if key is likely in the quotient filter

        Args:
            key (str|bytes): The element to check
        Return:
            bool: True if likely encountered, False if definitely not"""
        return self.check_alt(self.key_hash(key))

    def check_alt(self, hash_value: int) -> bool:
        """Check to see if the pre-calculated hash is likely in the quotient filter

        Args:
            hash_value (int): The element to check
        Return:
            bool: True if likely encountered, False if definitely not"""
        hash_value &= _HASH_MASK
        return self._slots.contains(hash_value >> self._r, hash_value & ((1 << self._r) - 1))

    def hashes(self) -> Iterator[int]:
        """A generator over the hashes in the quotient filter, in increasing order

        Yields:
            int: The next hash stored in the quotient filter"""
        slots, r = self._slots, self._r
        for quot, first, last in slots.runs():
            for rem in slots.read(first, last):
                yield (quot << r) | rem

    def key_hash(self, key: KeyT) -> int:
        """The hash value of `key`: what the `*_alt` methods take and `get_hashes()` returns

        Args:
            key (str|bytes): The element to hash
        Returns:
            int: The hash function's result for `key`, mixed, lower 32 bits"""
        return _fmix64(self._hash_func(key, 0)) & _HASH_MASK

    def get_hashes(self) -> list[int]:
        """Get the hashes from the quotient filter as a list, in increasing order

        Returns:
            list(int): The hash values stored in the quotient filter"""
        return list(self.hashes())

    def resize(self, quotient: int | None = None) -> None:
        """Resize the quotient filter to use the new quotient size

        Args:
            quotient (int): The new quotient to use
        Note:
            If `None` is provided, the quotient filter will double in size (quotient + 1)
        Raises:
            QuotientFilterError: When the new quotient will not accommodate the elements already added,
                or when expanding a filter that already has a quotient of 31"""
        if quotient is None:
            if self._q == 31:
                raise QuotientFilterError(
                    "Unable to expand; the quotient filter is at its largest size (quotient of 31)"
                )
            quotient = self._q + 1

        quotient = _check_quotient(quotient)
        if self.elements_added >= (1 << quotient):
            raise QuotientFilterError("Unable to shrink since there will be too many elements in the quotient filter")

        r = 32 - quotient
        slots = self._new_slots(quotient)
        runs: dict[int, list[int]] = {}
        for _h in self.hashes():  # increasing order, so each run stays sorted
            runs.setdefault(_h >> r, []).append(_h & ((1 << r) - 1))
        slots.fill([[quot, rems] for quot, rems in runs.items()])
        elements = self._elements_added
        self._reset(quotient, slots)
        self._elements_added = elements
        self._changed()

    def merge(self, second: "QuotientFilter") -> None:
        """Merge the `second` quotient filter into the first

        Args:
            second (QuotientFilter): The quotient filter to merge
        Raises:
            TypeError: When `second` is not a QuotientFilter
            QuotientFilterError: When the hash functions do not match
        Note:
            The hashing function between the two filters should match
        Note:
            Errors can occur if the quotient filter being inserted into does not expand (i.e., auto_expand=False)"""
        if not isinstance(second, QuotientFilter):
            raise TypeError("The parameter second must be of type QuotientFilter")
        if self._hash_func("test", 0) != second._hash_func("test", 0):
            raise QuotientFilterError("Hash functions do not match")

        for _h in second.get_hashes():
            self.add_alt(_h)

    def clear(self) -> None:
        """Remove every element from the quotient filter, keeping its current size and settings"""
        self._slots.clear()
        self._elements_added = 0
        self._changed()

    def validate_metadata(self) -> bool:
        """Check that the runs, their metadata, and the element count are consistent

        Returns:
            bool: True if the filter is valid; False otherwise"""
        if not self._slots.check():
            return False
        total = 0
        for _, first, last in self._slots.runs():
            run = self._slots.read(first, last)
            if any(a >= b for a, b in pairwise(run)):  # each run is strictly increasing
                return False
            total += len(run)
        return total == self._elements_added

    def export(self, file: Path | str | IOBase | mmap) -> None:
        """Export the quotient filter to a file

        Args:
            file (str | Path | IOBase | mmap): Where to write it"""
        _export(self, file)

    def _header(self) -> bytes:
        """The export header"""
        counts = (self._elements_added,) * 3  # elements added, unique elements, slots used
        return _pack_header(self._MAGIC, self, counts)

    def _new_slots(self, quotient: int) -> Slots:
        """Empty slots for the quotient"""
        return Slots(quotient, 32 - quotient)

    def _changed(self) -> None:
        """Called after every change to the elements (the on-disk filter records them)"""

    def _parse(self, data: BytesLike | mmap) -> None:
        """Load an export

        Raises:
            InitializationError: When it is not a valid export"""
        name = self.__class__.__name__
        data = bytes(data)
        quotient, auto_expand, counts, max_load = _unpack_header(data, self._MAGIC, 31, name)
        if len(set(counts)) != 1 or counts[0] > 1 << quotient:
            raise InitializationError(f"{name}: invalid byte stream; invalid element counts")
        self._reset(quotient, Slots.frombytes(quotient, 32 - quotient, data[_HEADER.size :]))
        self._elements_added = counts[0]
        self._auto_resize, self._max_load_factor = auto_expand, max_load
        if not self.validate_metadata():
            raise InitializationError(f"{name}: invalid byte stream; inconsistent slots")
