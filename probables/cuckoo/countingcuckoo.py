"""Counting Cuckoo Filter, python implementation
License: MIT
Author: Tyler Barrus (barrust@gmail.com)
"""

from array import array
from collections.abc import Sequence

from probables.cuckoo._layer import COUNT_TYPECODE
from probables.cuckoo.cuckoo import BucketsView, CuckooFilter
from probables.hashes import KeyT


class CountingCuckooFilter(CuckooFilter):
    """Simple Counting Cuckoo Filter implementation

    Args:
        capacity (int): The number of bins
        bucket_size (int): The number of buckets per bin; between 1 and 1,024
        max_swaps (int): The number of cuckoo swaps before stopping; between 1 and 100,000
        expansion_rate (int): The rate at which to expand; an integer between 2 and 16
        auto_expand (bool): If the filter should automatically expand
        finger_size (int): The size of the fingerprint to use in bytes (between 1 and 4)
        filepath (str): The path to the file to load or None if no file
        hash_function (function): Hashing strategy function to use `hf(key, seed)`, called with seed 0; \
            it must return a 64 bit hash, like the default (see `CuckooFilter`)
    Returns:
        CountingCuckooFilter: A Cuckoo Filter object
    Note:
        Two different keys that share a fingerprint and a bucket (as often as a false positive)
        share a count. Once the filter has expanded, removing a key can also lower the count of another
        key in an older table that the removed key matches there, at the same rate."""

    __slots__ = ()

    @property
    def _counting(self) -> bool:
        return True

    @property
    def unique_elements(self) -> int:
        """int: unique number of elements inserted"""
        return self._unique_elements

    @property
    def buckets(self) -> Sequence[list["CountingCuckooBin"]]:  # type: ignore
        """Sequence(list): A read-only view of the fingerprints and counts in each bin, layer by layer

        Note:
            Not settable; each bin is built when it is accessed, and changing it does not change the filter"""
        return BucketsView(self._layers, CountingCuckooBin)

    def add(self, key: KeyT) -> int:  # type: ignore[override]
        """Add element key to the filter

        Args:
            key (str): The element to add
        Returns:
            int: The count of the element after adding it
        Raises:
            CuckooFilterFullError: When element not inserted after maximum number of swaps or 'kicks'
            OverflowError: When the count of the element would not fit in 32 bits"""
        hash_val = self._key_hash(key)
        mixed = self._index_hash(hash_val)
        found = self._find(mixed)
        if found is not None:
            layer, slot = found
            layer.counts[slot] += 1  # type: ignore
            self._inserted_elements += 1
            return layer.counts[slot]  # type: ignore
        self._insert(mixed, 1)
        self._unique_elements += 1
        self._inserted_elements += 1
        return 1

    def check(self, key: KeyT) -> int:  # type: ignore
        """Check if an element is in the filter

        Args:
            key (str): Element to check
        Returns:
            int: The number of times inserted into the filter"""
        hash_val = self._key_hash(key)
        found = self._find(self._index_hash(hash_val))
        if found is None:
            return 0
        layer, slot = found
        return layer.counts[slot]  # type: ignore

    def remove(self, key: KeyT) -> int:  # type: ignore[override]
        """Remove an element from the filter

        Args:
            key (str): Element to remove
        Returns:
            int: The count of the element after removing it; 0 if it was not present"""
        hash_val = self._key_hash(key)
        found = self._find(self._index_hash(hash_val))
        if found is None:
            return 0
        layer, slot = found
        layer.counts[slot] -= 1  # type: ignore
        self._inserted_elements -= 1
        count = layer.counts[slot]  # type: ignore
        if count == 0:
            layer.clear(slot)
            self._unique_elements -= 1
        return count


class CountingCuckooBin:
    """A copy of a fingerprint and its count, as returned by `CountingCuckooFilter.buckets`

    Note:
        Changing a bin does not change the filter; use `CountingCuckooFilter.add()` and `remove()`"""

    # keep it lightweight
    __slots__ = ["__bin"]

    def __init__(self, fingerprint: int, count: int) -> None:
        """init"""
        self.__bin = array(COUNT_TYPECODE, [fingerprint, count])

    def __contains__(self, val: int) -> bool:
        """setup the `in` construct"""
        return self.__bin[0] == val

    def get_array(self):
        """return the array implementation"""
        return self.__bin

    @property
    def finger(self) -> int:
        """fingerprint property"""
        return self.__bin[0]

    @property
    def count(self) -> int:
        """count property"""
        return self.__bin[1]

    def __repr__(self) -> str:
        """how do we represent this?"""
        return self.__str__()

    def __str__(self) -> str:
        """convert it into a string"""
        return f"(fingerprint:{self.__bin[0]} count:{self.__bin[1]})"
