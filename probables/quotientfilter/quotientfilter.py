"""Quotient Filter, python implementation
License: MIT
Author: Tyler Barrus (barrust@gmail.com)
"""

import math
import operator
import sys
from array import array
from collections.abc import Iterator
from io import BytesIO, IOBase
from mmap import mmap
from pathlib import Path
from struct import Struct
from typing import TextIO

from probables.exceptions import InitializationError, QuotientFilterError
from probables.hashes import KeyT, SimpleHashT, fnv_1a_32
from probables.utilities import Bitarray, BytesLike, MMap, deprecated, is_valid_file, resolve_path

_HASH_MASK = 0xFFFFFFFF  # the quotient and remainder together use 32 bits of the hash
# the array type code that holds each remainder size; "I" and "L" vary in size by platform
_TYPE_CODES = {8: "B", 16: "H", 32: next(c for c in ("I", "L") if array(c).itemsize == 4)}


def _remainder_storage(r_bits: int) -> tuple[int, str]:
    """The bits per slot, and the array type code, that hold remainders of `r_bits` bits"""
    bits = 8 if r_bits <= 8 else 16 if r_bits <= 16 else 32
    return bits, _TYPE_CODES[bits]


def _array_to_le_bytes(arr: array) -> bytes:
    """Serialize an integer array in little-endian byte order"""
    if sys.byteorder == "big" and arr.itemsize > 1:  # pragma: no cover
        swapped = array(arr.typecode, arr)
        swapped.byteswap()
        return swapped.tobytes()
    return arr.tobytes()


def _array_from_le_bytes(typecode: str, data: bytes) -> array:
    """Deserialize an integer array from little-endian byte order"""
    arr = array(typecode)
    arr.frombytes(data)
    if sys.byteorder == "big" and arr.itemsize > 1:  # pragma: no cover
        arr.byteswap()
    return arr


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


class QuotientFilter:
    """Simple Quotient Filter implementation

    Args:
        quotient (int): The size of the quotient to use
        auto_expand (bool): Automatically expand or not
        hash_function (function): Hashing strategy function to use `hf(key, number)`;
            only the lower 32 bits of the hash are used
        filepath (str|Path): The path to the file to load or None if no file
    Returns:
        QuotientFilter: The initialized filter
    Raises:
        QuotientFilterError: Raised when unable to initialize with invalid parameters
        InitializationError: Raised when unable to load from `filepath`
    Note:
        The size of the QuotientFilter will be 2**q
    Note:
        The quotient and remainder together store 32 bits of each hash, so the false positive rate is about
        `elements_added / 2**32` and does not change when the filter expands"""

    __slots__ = (
        "_q",
        "_r",
        "_size",
        "_elements_added",
        "_hash_func",
        "_int_type_code",
        "_bits_per_elm",
        "_is_occupied",
        "_is_continuation",
        "_is_shifted",
        "_filter",
        "_max_load_factor",
        "_auto_resize",
        "__mod_size",
    )

    # header: magic(4) + version(1); bitarrays + remainders follow; footer: quotient(1) + elements_added(8) + max_lf(8)
    __HEADER_STRUCT = Struct("<4sB")
    __FOOTER_STRUCT = Struct("<BQd")
    _QF_MAGIC = b"PQFL"
    _QF_VERSION = 1

    def __init__(
        self,
        quotient: int = 20,
        auto_expand: bool = True,
        hash_function: SimpleHashT | None = None,
        filepath: str | Path | None = None,
    ):  # needs to be parameterized
        if filepath is not None:
            if not is_valid_file(filepath) or not resolve_path(filepath).is_file():
                raise InitializationError(f"{self.__class__.__name__}: failed to load provided file")
            self._auto_resize = bool(auto_expand)
            self._hash_func = fnv_1a_32 if hash_function is None else hash_function  # type: ignore
            self._load(filepath)
        else:
            quotient = _check_quotient(quotient)
            self.__set_params(quotient, auto_expand, hash_function)

    @classmethod
    def frombytes(
        cls,
        b: BytesLike,
        auto_expand: bool = True,
        hash_function: SimpleHashT | None = None,
    ) -> "QuotientFilter":
        """Create a QuotientFilter from bytes

        Args:
            b (BytesLike): The bytes to load as a QuotientFilter
            auto_expand (bool): Automatically expand or not
            hash_function (function): Hashing strategy function to use `hf(key, number)`
        Returns:
            QuotientFilter: A QuotientFilter object
        Raises:
            InitializationError: When the byte stream is invalid"""
        qf = cls(quotient=3, auto_expand=auto_expand, hash_function=hash_function)
        qf._parse_bytes(b)
        return qf

    def __bytes__(self) -> bytes:
        """Export QuotientFilter to `bytes`"""
        with BytesIO() as filepointer:
            self.export(filepointer)
            return filepointer.getvalue()

    def __set_params(self, quotient: int, auto_expand: bool, hash_function: SimpleHashT | None):
        self._q: int = quotient
        self._r: int = 32 - quotient
        self._size: int = 1 << self._q  # same as 2**q
        self.__mod_size: int = self._size - 1
        self._elements_added: int = 0
        self._auto_resize: bool = auto_expand
        self._hash_func: SimpleHashT = fnv_1a_32 if hash_function is None else hash_function  # type: ignore
        self._max_load_factor: float = 0.85

        # ensure we use the smallest type possible to reduce memory wastage
        self._bits_per_elm, self._int_type_code = _remainder_storage(self._r)

        self._is_occupied = Bitarray(self._size)
        self._is_continuation = Bitarray(self._size)
        self._is_shifted = Bitarray(self._size)
        self._filter = array(self._int_type_code, [0]) * self._size

    def __contains__(self, val: KeyT) -> bool:
        """setup the `in` keyword"""
        return self.check(val)

    def __len__(self) -> int:
        """The number of elements in the filter (the same as `elements_added`)"""
        return self._elements_added

    @property
    def quotient(self) -> int:
        """int: The size of the quotient, in bits"""
        return self._q

    @property
    def remainder(self) -> int:
        """int: The size of the remainder, in bits"""
        return self._r

    @property
    @deprecated("0.8.0", "use `size` for the number of slots, or `len()` for the number of elements")
    def num_elements(self) -> int:
        """int: The number of slots in the filter, the same as `size`

        Note:
            Deprecated; it will be removed in 0.8.0. Use `size` for the number of slots, or `len()`
            for the number of elements"""
        return self._size

    @property
    def elements_added(self) -> int:
        """int: The number of elements added to the filter"""
        return self._elements_added

    @property
    def bits_per_elm(self) -> int:
        """int: The number of bits used per element"""
        return self._bits_per_elm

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
        if not 0 < val <= 1:
            raise QuotientFilterError(
                f"Invalid max load factor; it must be greater than 0 and at most 1; {val} was provided"
            )
        self._max_load_factor = val

    def add(self, key: KeyT) -> None:
        """Add key to the quotient filter

        Args:
            key (str|bytes): The element to add
        Raises:
            QuotientFilterError: Raised when no locations are available in which to insert"""
        _hash = self._hash_func(key, 0)
        self.add_alt(_hash)

    def add_alt(self, _hash: int) -> None:
        """Add the pre-hashed value to the quotient filter

        Args:
            _hash (int): The element to add
        Raises:
            QuotientFilterError: Raised when no locations are available in which to insert"""
        _hash &= _HASH_MASK
        key_quotient = _hash >> self._r
        key_remainder = _hash & ((1 << self._r) - 1)
        if self._contained_at_loc(key_quotient, key_remainder) != -1:
            return
        if self._auto_resize and self.load_factor >= self._max_load_factor:
            self.resize()
            key_quotient = _hash >> self._r
            key_remainder = _hash & ((1 << self._r) - 1)
        self._add(key_quotient, key_remainder)

    def remove(self, key: KeyT) -> None:
        """Remove key from the quotient filter

        Args:
            key (str|bytes): The element to remove
        """
        _hash = self._hash_func(key, 0)
        self.remove_alt(_hash)

    def remove_alt(self, _hash: int) -> None:
        """Remove the pre-hashed value from the quotient filter

        Args:
            _hash (int): The element to remove
        """
        _hash &= _HASH_MASK
        key_quotient = _hash >> self._r
        key_remainder = _hash & ((1 << self._r) - 1)
        self._remove_element(key_quotient, key_remainder)

    def check(self, key: KeyT) -> bool:
        """Check to see if key is likely in the quotient filter

        Args:
            key (str|bytes): The element to check
        Return:
            bool: True if likely encountered, False if definitely not"""
        _hash = self._hash_func(key, 0)
        return self.check_alt(_hash)

    def check_alt(self, _hash: int) -> bool:
        """Check to see if the pre-calculated hash is likely in the quotient filter

        Args:
            _hash (int): The element to check
        Return:
            bool: True if likely encountered, False if definitely not"""
        _hash &= _HASH_MASK
        key_quotient = _hash >> self._r
        key_remainder = _hash & ((1 << self._r) - 1)
        return self._contained_at_loc(key_quotient, key_remainder) != -1

    def hashes(self) -> Iterator[int]:
        """A generator over the hashes in the quotient filter

        Yields:
            int: The next hash stored in the quotient filter"""
        queue: list[int] = []

        # find the first location that is empty or, if there may be no such location, the start of a cluster
        start = 0
        while not (self._is_empty_element(start) or self._is_cluster_start(start)):
            start += 1

        cur_quot = 0
        for i in range(start, self._size + start):  # this will allow for wrap-arounds
            idx = i % self._size
            is_occupied = self._is_occupied.check_bit(idx)
            is_continuation = self._is_continuation.check_bit(idx)
            is_shifted = self._is_shifted.check_bit(idx)
            # Nothing here, keep going
            if is_occupied + is_continuation + is_shifted == 0:
                continue

            if is_occupied == 1:  # keep track of the indicies that match a hashed quotient
                queue.append(idx)

            #  run start
            if self._is_run_start(idx):
                cur_quot = queue.pop(0)

            yield (cur_quot << self._r) + self._filter[idx]

    def get_hashes(self) -> list[int]:
        """Get the hashes from the quotient filter as a list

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

        hashes = self.get_hashes()

        max_load_factor = self._max_load_factor
        self.__set_params(quotient, self._auto_resize, self._hash_func)
        self._max_load_factor = max_load_factor

        for _h in hashes:
            self.add_alt(_h)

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

        for _h in second.hashes():
            self.add_alt(_h)

    def clear(self) -> None:
        """Remove every element from the quotient filter, keeping its current size and settings"""
        self._is_occupied.clear()
        self._is_continuation.clear()
        self._is_shifted.clear()
        self._filter[:] = array(self._int_type_code, [0]) * self._size
        self._elements_added = 0

    def export(self, file: Path | str | IOBase | mmap) -> None:
        """Export the quotient filter to a file or file-like object

        Args:
            file (Path|str|IOBase|mmap): Path or open binary stream to export to"""
        if not isinstance(file, IOBase | mmap):
            file = resolve_path(file)
            with open(file, "wb") as filepointer:
                self.export(filepointer)  # type: ignore[arg-type]
        else:
            file.write(self.__HEADER_STRUCT.pack(self._QF_MAGIC, self._QF_VERSION))
            file.write(self._is_occupied.bitarray.tobytes())
            file.write(self._is_continuation.bitarray.tobytes())
            file.write(self._is_shifted.bitarray.tobytes())
            file.write(_array_to_le_bytes(self._filter))
            file.write(self.__FOOTER_STRUCT.pack(self._q, self._elements_added, self._max_load_factor))

    def _load(self, file: Path | str | IOBase | mmap | BytesLike) -> None:
        """Load the quotient filter from a file, stream, or bytes"""
        if isinstance(file, bytes | bytearray | memoryview):
            self._parse_bytes(file)
        elif isinstance(file, IOBase | mmap):
            self._parse_bytes(file.read())
        else:
            path = resolve_path(file)
            if path.stat().st_size == 0:
                raise InitializationError(f"{self.__class__.__name__}: invalid byte stream")
            with MMap(path) as filepointer:
                self._parse_bytes(filepointer)

    def _parse_bytes(self, data: BytesLike | mmap) -> None:
        """Parse and validate an exported QuotientFilter byte stream"""
        name = self.__class__.__name__
        payload = bytes(data)
        header_size, footer_size = self.__HEADER_STRUCT.size, self.__FOOTER_STRUCT.size
        if len(payload) < header_size + footer_size:
            raise InitializationError(f"{name}: invalid byte stream")
        magic, version = self.__HEADER_STRUCT.unpack_from(payload)
        if magic != self._QF_MAGIC or version != self._QF_VERSION:
            raise InitializationError(f"{name}: invalid byte stream; not an exported {name}")

        quotient, elements_added, max_load_factor = self.__FOOTER_STRUCT.unpack_from(
            payload, len(payload) - footer_size
        )
        if quotient < 3 or quotient > 31 or not math.isfinite(max_load_factor) or not 0 < max_load_factor <= 1:
            raise InitializationError(f"{name}: invalid byte stream")

        size = 1 << quotient
        r_bits = 32 - quotient
        bits_per_elm, type_code = _remainder_storage(r_bits)
        bit_bytes = size // 8
        filt_bytes = size * (bits_per_elm // 8)
        body = payload[header_size:-footer_size]
        if len(body) != 3 * bit_bytes + filt_bytes:
            raise InitializationError(f"{name}: invalid byte stream; payload length mismatch")

        occ_bytes = body[:bit_bytes]
        cont_bytes = body[bit_bytes : 2 * bit_bytes]
        shift_bytes = body[2 * bit_bytes : 3 * bit_bytes]
        rem_bytes = body[3 * bit_bytes :]

        if any(c & ~s for c, s in zip(cont_bytes, shift_bytes, strict=True)):
            raise InitializationError(f"{name}: invalid metadata bits")
        non_empty = sum((o | c | s).bit_count() for o, c, s in zip(occ_bytes, cont_bytes, shift_bytes, strict=True))
        occupied = sum(o.bit_count() for o in occ_bytes)
        if elements_added != non_empty or occupied > elements_added or (elements_added > 0 and occupied == 0):
            raise InitializationError(f"{name}: invalid element count")

        filt = _array_from_le_bytes(type_code, rem_bytes)
        if max(filt) >= (1 << r_bits):
            raise InitializationError(f"{name}: invalid remainder value")

        self.__set_params(quotient, self._auto_resize, self._hash_func)
        self._is_occupied._bitarray = array("B", occ_bytes)
        self._is_continuation._bitarray = array("B", cont_bytes)
        self._is_shifted._bitarray = array("B", shift_bytes)
        self._filter = filt
        self._elements_added = elements_added
        self._max_load_factor = max_load_factor

    def _shift_insert(self, q: int, r: int, orig_idx: int, insert_idx: int, flag: int):
        """Insert the element q and r by shifting elements as needed"""
        if self._is_empty_element(insert_idx):
            self._filter[insert_idx] = r
            self._is_occupied[q] = 1
            self._is_continuation[insert_idx] = 1 if insert_idx != orig_idx else 0
            self._is_shifted[insert_idx] = 1 if insert_idx != q else 0

        else:
            next_idx = (insert_idx + 1) & self.__mod_size

            while True:
                was_empty = self._is_empty_element(next_idx)

                temp = self._is_continuation[next_idx]
                self._is_continuation[next_idx] = self._is_continuation[insert_idx]
                self._is_continuation[insert_idx] = temp

                self._is_shifted[next_idx] = 1

                temp = self._filter[next_idx]
                self._filter[next_idx] = self._filter[insert_idx]
                self._filter[insert_idx] = temp

                if was_empty:
                    break

                next_idx = (next_idx + 1) & self.__mod_size

            self._filter[insert_idx] = r
            self._is_occupied[q] = 1
            self._is_continuation[insert_idx] = 1 if insert_idx != orig_idx else 0
            self._is_shifted[insert_idx] = 1 if insert_idx != q else 0

            if flag == 1:
                self._is_continuation[(insert_idx + 1) & self.__mod_size] = 1

    def _get_start_index(self, quotient: int) -> int:
        """Get the starting index for the quotient"""
        if self._is_empty_element(quotient):
            return quotient

        j = quotient
        cnts: int = 0

        while True:
            if j == quotient or self._is_occupied[j] == 1:
                cnts += 1

            if self._is_shifted[j] == 1:
                j = (j - 1) & self.__mod_size
            else:
                break

        while True:
            if self._is_continuation[j] == 0:
                if cnts == 1:
                    break
                cnts -= 1

            j = (j + 1) & self.__mod_size

        return j

    def _add(self, q: int, r: int):
        """Add an quotient into the filter"""
        if self._size == self._elements_added:
            raise QuotientFilterError("Unable to insert the element due to insufficient space")
        if self._is_empty_element(q):
            self._filter[q] = r
            self._is_occupied[q] = 1

        else:
            start_idx = self._get_start_index(q)

            if self._is_occupied[q] == 0:
                self._shift_insert(q, r, start_idx, start_idx, 0)

            else:
                orig_start_idx = start_idx
                starts = 0
                f = (
                    self._is_occupied.check_bit(start_idx)
                    + self._is_continuation.check_bit(start_idx)
                    + self._is_shifted.check_bit(start_idx)
                )

                while starts == 0 and f != 0 and r > self._filter[start_idx]:
                    start_idx = (start_idx + 1) & self.__mod_size

                    if self._is_continuation[start_idx] == 0:
                        starts += 1

                    f = (
                        self._is_occupied.check_bit(start_idx)
                        + self._is_continuation.check_bit(start_idx)
                        + self._is_shifted.check_bit(start_idx)
                    )

                if starts == 1:
                    self._shift_insert(q, r, orig_start_idx, start_idx, 0)
                else:
                    self._shift_insert(q, r, orig_start_idx, start_idx, 1)
        self._elements_added += 1

    def _remove_element(self, q: int, r: int) -> None:
        idx = self._contained_at_loc(q, r)
        if idx == -1:
            return

        if self._elements_added == self._size:
            self._remove_from_full(q, r)
            return

        self._elements_added -= 1

        next_idx = (idx + 1) & self.__mod_size
        remove_orig_idx = self._should_remove_orig_idx(idx, next_idx)

        if self._is_empty_element(next_idx) or self._is_cluster_start(next_idx):
            self._remove_and_clear_bits(idx, q, remove_orig_idx)
            return

        min_idx = self._find_cluster_start(idx)
        idx, next_idx = self._handle_first_move(idx, next_idx)
        idx, next_idx = self._shift_elements(idx, next_idx)
        self._clear_last_element(idx)
        if remove_orig_idx:
            self._is_occupied[q] = 0
        self._fixup_cluster(min_idx, next_idx)

    def _remove_from_full(self, q: int, r: int) -> None:
        """Remove an element when there is no empty location that would end the shifting"""
        hashes = self.get_hashes()
        hashes.remove((q << self._r) + r)

        self.clear()

        for _h in hashes:
            self._add(_h >> self._r, _h & ((1 << self._r) - 1))

    def _should_remove_orig_idx(self, idx: int, next_idx: int) -> bool:
        return self._is_run_or_cluster_start(idx) and self._is_continuation[next_idx] == 0

    def _remove_and_clear_bits(self, idx: int, q: int, remove_orig_idx: bool) -> None:
        self._filter[idx] = 0
        self._is_occupied.clear_bit(idx)
        self._is_continuation.clear_bit(idx)
        self._is_shifted.clear_bit(idx)
        if remove_orig_idx:
            self._is_occupied[q] = 0

    def _find_cluster_start(self, idx: int) -> int:
        min_idx = idx
        while not self._is_cluster_start(min_idx):
            min_idx = (min_idx - 1) & self.__mod_size
        return min_idx

    def _handle_first_move(self, idx: int, next_idx: int):
        if self._is_run_or_cluster_start(idx) and self._is_continuation[next_idx] == 1:
            self._filter[idx] = self._filter[next_idx]
            self._is_continuation[idx] = 0
            self._is_shifted[idx] = self._is_shifted[next_idx]
            idx = next_idx
            next_idx = (idx + 1) & self.__mod_size
        return idx, next_idx

    def _shift_elements(self, idx: int, next_idx: int):
        while not self._is_cluster_start(next_idx) and not self._is_empty_element(next_idx):
            self._filter[idx] = self._filter[next_idx]
            self._is_continuation[idx] = self._is_continuation[next_idx]
            self._is_shifted[idx] = self._is_shifted[next_idx]
            idx = next_idx
            next_idx = (idx + 1) & self.__mod_size
        return idx, next_idx

    def _clear_last_element(self, idx: int) -> None:
        self._filter[idx] = 0
        self._is_continuation[idx] = 0
        self._is_shifted[idx] = 0
        self._is_occupied[idx] = 0

    def _fixup_cluster(self, min_idx: int, next_idx: int) -> None:
        cur_quot = -1
        queue: list[int] = []
        while min_idx != next_idx:
            if self._is_occupied[min_idx] == 1:
                queue.append(min_idx)
            if self._is_run_start(min_idx) == 1:
                cur_quot = queue.pop(0)
            if cur_quot == min_idx:
                self._is_continuation[min_idx] = 0
                self._is_shifted[min_idx] = 0
                self._is_occupied[min_idx] = 1
            min_idx = (min_idx + 1) & self.__mod_size

    def _contained_at_loc(self, q: int, r: int) -> int:
        """returns the index location of the element, or -1 if not present"""
        if self._is_occupied[q] == 0:
            return -1

        start_idx = self._get_start_index(q)
        starts = 0

        while self._is_empty_element(start_idx) is False:
            if self._is_continuation[start_idx] == 0:
                starts += 1

            if starts == 2 or self._filter[start_idx] > r:
                break

            if self._filter[start_idx] == r:
                return start_idx

            start_idx = (start_idx + 1) & self.__mod_size

        return -1

    def _is_cluster_start(self, elt: int) -> bool:
        """Does this `elt` sit at the beginning of a cluster?"""
        return self._is_occupied[elt] == 1 and self._is_continuation[elt] == 0 and self._is_shifted[elt] == 0

    def _is_run_start(self, elt: int) -> bool:
        """Does `elt` sit at the beginning of a run?"""
        return self._is_continuation[elt] != 1 and (self._is_occupied[elt] == 1 or self._is_shifted[elt] == 1)

    def _is_run_or_cluster_start(self, elt: int) -> bool:
        if self._is_cluster_start(elt):
            return True
        return bool(self._is_run_start(elt))

    def _is_empty_element(self, elt: int) -> bool:
        """Is this an empty element?"""
        return (self._is_occupied[elt] + self._is_continuation[elt] + self._is_shifted[elt]) == 0

    def print(self, file: TextIO = sys.stdout):
        """show the bits and the run/cluster/continuation/empty status, defaults to `sys.stdout`"""
        print("idx\t--\tO-C-S\tStatus", file=file)
        print("----------------------------------------", file=file)
        for i in range(self._size):
            print(
                f"{i}\t--\t{self._is_occupied[i]}-{self._is_continuation[i]}-{self._is_shifted[i]}"
                f"\t{self._element_is(i)}",
                file=file,
            )

    def validate_metadata(self, verbose=False) -> bool:
        """Check for invalid bit settings, per the wikipedia documentation

        Args:
            verbose (bool): Print which index in the quotient filter failed
        Returns:
            bool: True if the metadata bits are all passing; False otherwise"""
        is_valid = True
        for i in range(self._size):
            if self._is_occupied[i] == 0 and self._is_continuation[i] == 1 and self._is_shifted[i] == 0:
                if verbose:
                    print(f"Row failed: {i}")
                is_valid = False
            if self._is_occupied[i] == 1 and self._is_continuation[i] == 1 and self._is_shifted[i] == 0:
                if verbose:
                    print(f"Row failed: {i}")
                is_valid = False
        return is_valid

    def _element_is(self, idx):
        is_a = "Continuation"
        if self._is_empty_element(idx):
            is_a = "Empty"
        elif self._is_cluster_start(idx):
            is_a = "Cluster Start"
        elif self._is_run_start(idx):
            is_a = "Run Start"
        return is_a
