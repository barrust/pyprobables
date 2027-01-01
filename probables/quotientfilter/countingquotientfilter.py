"""Counting Quotient Filter, python implementation
License: MIT
Author: Tyler Barrus (barrust@gmail.com)

The counting quotient filter of Pandey, Bender, Johnson, and Patro, "A General-Purpose Counting Filter: Making
Every Bit Count" (SIGMOD 2017, section 4), and its reference implementation, https://github.com/saltsystemslab/cqf:
a rank-and-select quotient filter (see `_slots`) that stores a count after each remainder added more than once.
Within a run the remainders are strictly increasing, so a slot that breaks that order starts a count
"""

from collections.abc import Iterator
from io import BytesIO, IOBase
from mmap import mmap
from pathlib import Path

from probables.exceptions import InitializationError, QuotientFilterError
from probables.hashes import KeyT, SimpleHashT, _fmix64, fnv_1a
from probables.quotientfilter._slots import Slots
from probables.quotientfilter.quotientfilter import (
    _HEADER,
    _MIN_LOAD_FACTOR,
    _check_quotient,
    _export,
    _pack_header,
    _read_file,
    _unpack_header,
)
from probables.utilities import BytesLike, is_valid_file

_HASH_MASK = 0xFFFFFFFF  # the quotient and remainder together use 32 bits of the hash
_MAX_QUOTIENT = 30  # the counter encoding needs at least 2 remainder bits


def _encode_counter(rem: int, count: int, r_bits: int) -> list[int]:
    """Encode an entry: its remainder followed by its count, in remainder-sized slots

    For a remainder x: 1 is `x`; 2 is `x x`; 3 is `x 0 x` (`0 0 0` for x = 0); more than 3 is
    `x [0] digits x` for x > 0, the digits of count - 3 in base 2^r - 2 skipping 0 and x, with a 0
    first when the first digit is larger than x; and `0 digits 0 0` for x = 0, the digits of count - 4
    in base 2^r - 1 skipping 0"""
    if count < 1:
        raise ValueError(f"a count must be at least 1; {count} was provided")
    if count == 1:
        return [rem]
    if count == 2:
        return [rem, rem]
    if count == 3:
        return [0, 0, 0] if rem == 0 else [rem, 0, rem]

    digits = []
    if rem == 0:
        base = (1 << r_bits) - 1
        val = count - 4
        while True:
            digits.append(val % base + 1)
            val //= base
            if not val:
                break
        return [0, *reversed(digits), 0, 0]

    base = (1 << r_bits) - 2
    val = count - 3
    while True:
        digit = val % base + 1
        if digit >= rem:
            digit += 1
        digits.append(digit)
        val //= base
        if not val:
            break
    # the slot after the remainder must be smaller than it, so a decoder knows a counter follows
    marker = [0] if digits[-1] > rem else []
    return [rem, *marker, *reversed(digits), rem]


def _decode_short_counter(slots: list[int], idx: int) -> tuple[int, int, int] | None:
    """Decode an entry with a count of 1, 2, or 3; None if its count is larger"""
    rem = slots[idx]
    last = len(slots) - 1
    if idx == last:
        return rem, 1, idx + 1
    digit = slots[idx + 1]
    if idx + 1 == last or 0 < rem <= digit:  # the run ends, or the next slot is a repeat or a larger remainder
        return (rem, 2, idx + 2) if digit == rem else (rem, 1, idx + 1)
    if digit == 0 and slots[idx + 2] == rem:  # x 0 x, or 0 0 0
        return rem, 3, idx + 3
    if digit == 0 == rem:  # 0 0, then a larger remainder
        return 0, 2, idx + 2
    return None


def _decode_counter(slots: list[int], idx: int, r_bits: int) -> tuple[int, int, int]:
    """Decode the entry starting at slots[idx] of a run; returns (remainder, count, index of the next entry)"""
    short = _decode_short_counter(slots, idx)
    if short is not None:
        return short

    rem = slots[idx]
    last = len(slots) - 1
    base = (1 << r_bits) - (2 if rem else 1)
    cnt = 0
    end = idx + 1
    digit = slots[end]
    while digit != rem and end != last:
        if digit > rem:
            digit -= 1
        if digit and rem:
            digit -= 1
        cnt = cnt * base + digit
        end += 1
        digit = slots[end]

    if rem:
        return rem, cnt + 3, end + 1
    if end == last or slots[end + 1] != 0:
        return 0, 1, idx + 1  # a single 0 followed by larger remainders
    return 0, cnt + 4, end + 2


def _decode_run(slots: list[int], r_bits: int) -> list[list[int]]:
    """Decode a run into its [remainder, count] entries, in remainder order"""
    entries = []
    idx = 0
    while idx < len(slots):
        rem, count, idx = _decode_counter(slots, idx, r_bits)
        entries.append([rem, count])
    return entries


def _encode_run(entries: list[list[int]], r_bits: int) -> list[int]:
    """Encode [remainder, count] entries, in remainder order, into the slots of a run"""
    slots: list[int] = []
    for rem, count in entries:
        slots.extend(_encode_counter(rem, count, r_bits))
    return slots


class CountingQuotientFilter:
    """Counting Quotient Filter: a quotient filter that counts how many times each element was added

    Args:
        quotient (int): The size of the quotient to use, from 3 to 30
        auto_expand (bool): Automatically expand or not
        filepath (str | Path): An exported filter to load; its quotient, settings, and elements replace `quotient`
            and `auto_expand`
        hash_function (function): Hashing strategy function to use `hf(key, seed)`, called with seed 0;
            its result is mixed (as HyperLogLog does) and the lower 32 bits are used, the values that
            `get_hashes()` returns, the `*_alt` methods take and `key_hash()` computes. The default is the
            64 bit `fnv_1a`
    Returns:
        CountingQuotientFilter: The initialized filter
    Raises:
        QuotientFilterError: Raised when unable to initialize
        InitializationError: When `filepath` is missing or is not a valid export
    Note:
        The size of the CountingQuotientFilter will be 2**q
    Note:
        Each count is stored in the remainder slots after its element, so a large count takes a few slots,
        not one per copy (Pandey et al., SIGMOD 2017). Like `QuotientFilter`, it stores 32 bits of each
        hash, so two elements with the same 32-bit hash share a count"""

    _MAGIC = b"PYCQ"

    __slots__ = (
        "_q",
        "_r",
        "_size",
        "_elements_added",
        "_unique_elements",
        "_slots_used",
        "_hash_func",
        "_max_load_factor",
        "_auto_resize",
        "_slots",
    )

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
        self._max_load_factor: float = 0.85
        if filepath is not None:
            if not is_valid_file(filepath):
                raise InitializationError(f"{self.__class__.__name__}: failed to load provided file")
            self._parse(_read_file(filepath))
        else:
            self._reset(_check_quotient(quotient, _MAX_QUOTIENT))

    def _reset(self, quotient: int, slots: Slots | None = None) -> None:
        """Use the quotient, with these slots or new, empty ones"""
        self._q, self._r = quotient, 32 - quotient
        self._size = 1 << quotient
        self._elements_added = self._unique_elements = self._slots_used = 0
        self._slots = Slots(quotient, self._r) if slots is None else slots

    def __contains__(self, key: KeyT) -> bool:
        """setup the `in` keyword"""
        return self.check(key) > 0

    def __len__(self) -> int:
        """The number of elements in the filter, counting each time an element was added"""
        return self._elements_added

    def __bytes__(self) -> bytes:
        """Export the counting quotient filter to `bytes`"""
        with BytesIO() as filepointer:
            self.export(filepointer)
            return filepointer.getvalue()

    @classmethod
    def frombytes(cls, b: BytesLike, *, hash_function: SimpleHashT | None = None) -> "CountingQuotientFilter":
        """Create a counting quotient filter from the bytes of `export()`

        Args:
            b (bytes): The exported filter
            hash_function (function): The hash function it was built with
        Raises:
            InitializationError: When the bytes are not a valid export"""
        cqf = cls(3, hash_function=hash_function)
        cqf._parse(b)
        return cqf

    @property
    def quotient(self) -> int:
        """int: The size of the quotient, in bits"""
        return self._q

    @property
    def remainder(self) -> int:
        """int: The size of the remainder, in bits"""
        return self._r

    @property
    def size(self) -> int:
        """int: The number of slots in the filter (2**quotient)"""
        return self._size

    @property
    def elements_added(self) -> int:
        """int: The number of elements in the filter, counting each time an element was added"""
        return self._elements_added

    @property
    def unique_elements(self) -> int:
        """int: The number of distinct elements (hashes) in the filter"""
        return self._unique_elements

    @property
    def slots_used(self) -> int:
        """int: The number of slots holding remainders or counts"""
        return self._slots_used

    @property
    def load_factor(self) -> float:
        """float: The share of slots in use"""
        return self._slots_used / self._size

    @property
    def auto_expand(self) -> bool:
        """bool: Will the counting quotient filter automatically expand"""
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

    def add(self, key: KeyT, num_els: int = 1) -> int:
        """Add the key to the counting quotient filter

        Args:
            key (str|bytes): The element to add
            num_els (int): The number of times to add it
        Returns:
            int: The count of the element after adding it
        Raises:
            QuotientFilterError: Raised when num_els is not a positive integer, or when no locations are \
                available in which to insert"""
        return self.add_alt(self.key_hash(key), num_els)

    def add_alt(self, hash_value: int, num_els: int = 1) -> int:
        """Add the pre-hashed value to the counting quotient filter

        Args:
            hash_value (int): The hash of the element to add
            num_els (int): The number of times to add it
        Returns:
            int: The count of the element after adding it
        Raises:
            QuotientFilterError: Raised when num_els is not a positive integer, or when no locations are \
                available in which to insert"""
        self.__check_num_els(num_els)
        return self._update(hash_value & _HASH_MASK, num_els)

    def check(self, key: KeyT) -> int:
        """Check how many times the key was likely added

        Args:
            key (str|bytes): The element to check
        Returns:
            int: The count of the element; 0 if it was definitely not added"""
        return self.check_alt(self.key_hash(key))

    def check_alt(self, hash_value: int) -> int:
        """Check how many times the pre-hashed value was likely added

        Args:
            hash_value (int): The hash of the element to check
        Returns:
            int: The count of the element; 0 if it was definitely not added"""
        hash_value &= _HASH_MASK
        quot, rem = hash_value >> self._r, hash_value & ((1 << self._r) - 1)
        slots = self._slots.run(quot)
        idx = 0
        while idx < len(slots):
            entry_rem, count, idx = _decode_counter(slots, idx, self._r)
            if entry_rem == rem:
                return count
            if entry_rem > rem:
                break
        return 0

    def remove(self, key: KeyT, num_els: int = 1) -> int:
        """Remove the key from the counting quotient filter

        Args:
            key (str|bytes): The element to remove
            num_els (int): The number of times to remove it; removing more than its count removes it
        Returns:
            int: The count of the element after removing it"""
        return self.remove_alt(self.key_hash(key), num_els)

    def remove_alt(self, hash_value: int, num_els: int = 1) -> int:
        """Remove the pre-hashed value from the counting quotient filter

        Args:
            hash_value (int): The hash of the element to remove
            num_els (int): The number of times to remove it; removing more than its count removes it
        Returns:
            int: The count of the element after removing it"""
        self.__check_num_els(num_els)
        hash_value &= _HASH_MASK
        if not self._slots.occupied(hash_value >> self._r):
            return 0
        return self._update(hash_value, -num_els)

    def hashes(self) -> Iterator[tuple[int, int]]:
        """A generator over the hashes in the filter and their counts, in increasing order of hash

        Yields:
            tuple(int, int): The next hash stored in the filter and its count"""
        slots, r = self._slots, self._r
        for quot, first, last in slots.runs():
            for rem, count in _decode_run(slots.read(first, last), r):
                yield (quot << r) | rem, count

    def key_hash(self, key: KeyT) -> int:
        """The hash value of `key`: what the `*_alt` methods take and `get_hashes()` returns

        Args:
            key (str|bytes): The element to hash
        Returns:
            int: The hash function's result for `key`, mixed, lower 32 bits"""
        return _fmix64(self._hash_func(key, 0)) & _HASH_MASK

    def get_hashes(self) -> list[tuple[int, int]]:
        """Get the hashes in the filter and their counts, sorted by hash

        Returns:
            list(tuple(int, int)): The (hash, count) pairs"""
        return list(self.hashes())

    def resize(self, quotient: int | None = None) -> None:
        """Resize the counting quotient filter to use the new quotient size

        Args:
            quotient (int): The new quotient to use
        Note:
            If `None` is provided, the filter will double in size (quotient + 1)
        Raises:
            QuotientFilterError: When the elements already added, with their counts, will not fit in the new
                quotient, or when expanding a filter that already has a quotient of 30; the filter is unchanged
        Note:
            The filter has exactly the new quotient afterwards, even if that is over its `max_load_factor`;
            with `auto_expand`, the next add that needs more slots expands it"""
        if quotient is None:
            if self._q == _MAX_QUOTIENT:
                raise QuotientFilterError(
                    f"Unable to expand; the counting quotient filter is at its largest size "
                    f"(quotient of {_MAX_QUOTIENT})"
                )
            quotient = self._q + 1
        quotient = _check_quotient(quotient, _MAX_QUOTIENT)

        entries = list(self.hashes())
        needed = self._slots_needed(entries, quotient)
        if needed > (1 << quotient) - 1:
            raise QuotientFilterError(
                f"Unable to resize; the elements need {needed} slots and a quotient of {quotient} holds "
                f"{(1 << quotient) - 1}"
            )

        r_bits = 32 - quotient
        runs: dict[int, list[list[int]]] = {}
        for _hash, count in entries:  # increasing order, so each run's entries stay sorted
            runs.setdefault(_hash >> r_bits, []).append([_hash & ((1 << r_bits) - 1), count])
        slots = self._new_slots(quotient)
        slots.fill([[quot, _encode_run(run, r_bits)] for quot, run in runs.items()])
        counts = (self._elements_added, self._unique_elements)
        self._reset(quotient, slots)
        self._elements_added, self._unique_elements = counts
        self._slots_used = needed
        self._changed()

    def merge(self, second: "CountingQuotientFilter") -> None:
        """Merge the `second` counting quotient filter into this one, adding the counts

        Args:
            second (CountingQuotientFilter): The filter to merge
        Raises:
            TypeError: When `second` is not a CountingQuotientFilter
            QuotientFilterError: When the hash functions do not match, or the merged elements do not fit and
                the filter does not expand; the filter is unchanged
        Note:
            The hashing function between the two filters should match"""
        if not isinstance(second, CountingQuotientFilter):
            raise TypeError("The parameter second must be of type CountingQuotientFilter")
        if self._hash_func("test", 0) != second._hash_func("test", 0):
            raise QuotientFilterError("Hash functions do not match")
        entries = list(second.hashes())
        state = (self._q, self._slots.tobytes(), self._elements_added, self._unique_elements, self._slots_used)
        try:
            for _hash, count in entries:
                self._update(_hash, count)
        except BaseException:
            self.__restore(*state)
            raise

    def clear(self) -> None:
        """Remove every element from the filter, keeping its current size and settings"""
        self._slots.clear()
        self._elements_added = self._unique_elements = self._slots_used = 0
        self._changed()

    def validate_metadata(self) -> bool:
        """Check that the runs, their metadata, their counts, and the element totals are all consistent

        Returns:
            bool: True if the filter is valid; False otherwise"""
        if not self._slots.check():
            return False
        totals = [0, 0, 0]  # elements added, unique elements, slots used
        try:
            for _, first, last in self._slots.runs():
                slots = self._slots.read(first, last)
                entries = _decode_run(slots, self._r)
                rems = [rem for rem, _ in entries]
                if rems != sorted(set(rems)) or _encode_run(entries, self._r) != slots:
                    return False
                totals[0] += sum(count for _, count in entries)
                totals[1] += len(entries)
                totals[2] += len(slots)
        except (ValueError, IndexError):
            return False
        return tuple(totals) == (self._elements_added, self._unique_elements, self._slots_used)

    def export(self, file: Path | str | IOBase | mmap) -> None:
        """Export the counting quotient filter to a file

        Args:
            file (str | Path | IOBase | mmap): Where to write it"""
        _export(self, file)

    def _header(self) -> bytes:
        """The export header"""
        return _pack_header(self._MAGIC, self, (self._elements_added, self._unique_elements, self._slots_used))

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
        quotient, auto_expand, counts, max_load = _unpack_header(data, self._MAGIC, _MAX_QUOTIENT, name)
        elements, unique, used = counts
        if not unique <= elements or not unique <= used <= (1 << quotient) - 1:
            raise InitializationError(f"{name}: invalid byte stream; invalid element counts")
        self._reset(quotient, Slots.frombytes(quotient, 32 - quotient, data[_HEADER.size :]))
        self._elements_added, self._unique_elements, self._slots_used = counts
        self._auto_resize, self._max_load_factor = auto_expand, max_load
        if not self.validate_metadata():
            raise InitializationError(f"{name}: invalid byte stream; inconsistent slots")

    def __restore(self, quotient: int, data: bytes, elements: int, unique: int, used: int) -> None:
        """Put back the slots and counts saved before an operation that failed part-way"""
        saved = Slots.frombytes(quotient, 32 - quotient, data)
        slots = self._slots if quotient == self._q else self._new_slots(quotient)
        slots.buffer[: slots.nbytes] = saved.buffer
        self._reset(quotient, slots)
        self._elements_added, self._unique_elements, self._slots_used = elements, unique, used
        self._changed()

    @staticmethod
    def __check_num_els(num_els: int) -> None:
        if not isinstance(num_els, int) or isinstance(num_els, bool) or num_els < 1:
            raise QuotientFilterError(f"num_els must be a positive integer; {num_els!r} was provided")

    def _slots_needed(self, entries: list[tuple[int, int]], quotient: int) -> int:
        """The number of slots the (hash, count) entries take in a filter with `quotient`"""
        r_bits = 32 - quotient
        runs: dict[int, list[list[int]]] = {}
        for _hash, count in entries:
            runs.setdefault(_hash >> r_bits, []).append([_hash & ((1 << r_bits) - 1), count])
        return sum(len(_encode_run(sorted(run), r_bits)) for run in runs.values())

    def _change_count(self, old_slots: list[int], rem: int, change: int) -> tuple[int, int, list[int]]:
        """Apply `change` to the count of `rem` in a run; returns the old count, the new count, and the new slots"""
        entries = _decode_run(old_slots, self._r)
        entry_idx = next((i for i, (r, _) in enumerate(entries) if r >= rem), len(entries))
        found = entry_idx < len(entries) and entries[entry_idx][0] == rem
        old_count = entries[entry_idx][1] if found else 0
        new_count = max(old_count + change, 0)
        if new_count == old_count:
            return old_count, new_count, old_slots
        if not found:
            entries.insert(entry_idx, [rem, new_count])
        elif new_count == 0:
            del entries[entry_idx]
        else:
            entries[entry_idx][1] = new_count
        return old_count, new_count, _encode_run(entries, self._r)

    def _needs_resize(self, growth: int) -> bool:
        """Whether to expand before using `growth` more slots; raises if it can't fit and won't expand"""
        needed = self._slots_used + growth
        if growth <= 0 or (needed <= self._size - 1 and needed / self._size <= self._max_load_factor):
            return False
        if self._auto_resize:
            return True
        if needed > self._size - 1:
            raise QuotientFilterError("Unable to insert the element due to insufficient space")
        return False

    def _update(self, _hash: int, change: int) -> int:
        """Add `change` (negative to remove) to the count of `_hash`; returns the new count"""
        quot, rem = _hash >> self._r, _hash & ((1 << self._r) - 1)
        old_slots = self._slots.run(quot)
        old_count, new_count, new_slots = self._change_count(old_slots, rem, change)
        if new_count == old_count:
            return old_count
        growth = len(new_slots) - len(old_slots)
        if self._needs_resize(growth):
            self.resize()
            return self._update(_hash, change)
        self._slots.replace(quot, new_slots)
        self._slots_used += growth
        self._elements_added += new_count - old_count
        self._unique_elements += (new_count > 0) - (old_count > 0)
        self._changed()
        return new_count
