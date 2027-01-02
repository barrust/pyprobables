"""CountingBloomFilter, python implementation
License: MIT
Author: Tyler Barrus (barrust@gmail.com)
URL: https://github.com/barrust/counting_bloom
"""

from array import array
from collections import Counter
from pathlib import Path
from struct import Struct

from probables.blooms.bloom import BloomFilter
from probables.constants import UINT32_T_MAX, UINT64_T_MAX
from probables.exceptions import InitializationError, SimilarityError
from probables.hashes import HashFuncT, HashResultsT, KeyT
from probables.utilities import BytesLike, byte_view, is_hex_string, is_valid_file, resolve_path

MISMATCH_MSG = "The parameter second must be of type CountingBloomFilter"


def _verify_not_type_mismatch(second: "CountingBloomFilter") -> bool:
    """verify that there is not a type mismatch"""
    return isinstance(second, (CountingBloomFilter))


class CountingBloomFilter(BloomFilter):
    """Simple Counting Bloom Filter implementation for use in python;
    It can read and write the same format as the c version
    (https://github.com/barrust/counting_bloom)

    Args:
        est_elements (int): The number of estimated elements to be added
        false_positive_rate (float): The desired false positive rate
        filepath (str): Path to file to load
        hex_string (str): Hex based representation to be loaded
        hash_function (function): Hashing strategy function to use `hf(key, number)`
    Returns:
        CountingBloomFilter: A Counting Bloom Filter object

    Note:
        Initialization order of operations:
            1) From file
            2) From Hex String
            3) From params"""

    __slots__ = ("_filepath",)

    def __init__(
        self,
        est_elements: int | None = None,
        false_positive_rate: float | None = None,
        *,
        filepath: str | Path | None = None,
        hex_string: str | None = None,
        hash_function: HashFuncT | None = None,
    ) -> None:
        """setup the basic values needed"""
        self._filepath = None
        super().__init__(
            est_elements, false_positive_rate, filepath=filepath, hex_string=hex_string, hash_function=hash_function
        )

    def _load_init(self, filepath, hash_function, hex_string, est_elements, false_positive_rate):
        """Handle setting params and loading everything as needed"""
        self._bits_per_elm = 1.0
        self._type = "counting"
        self._typecode = "I"

        if filepath is not None:
            if not is_valid_file(filepath):
                raise InitializationError("Counting Bloom Filter: failed to load provided file")
            self._filepath = resolve_path(filepath)
            self._load(self._filepath, hash_function)
        elif hex_string is not None:
            if not is_hex_string(hex_string):
                raise InitializationError("Counting Bloom Filter: the hex string is not valid hex")
            self._load_hex(hex_string, hash_function)
        else:
            if est_elements is None or false_positive_rate is None:
                raise InitializationError("Insufficient parameters to set up the Counting Bloom Filter")
            # calc values
            fpr, n_hashes, n_bits = self._get_optimized_params(est_elements, false_positive_rate)
            self._set_values(est_elements, fpr, n_hashes, n_bits, hash_function)
            self._bloom_length = n_bits
            self._bloom = array(self._typecode, [0]) * self._bloom_length

    _IMPT_STRUCT = Struct("I")

    @classmethod
    def frombytes(cls, b: BytesLike, *, hash_function: HashFuncT | None = None) -> "CountingBloomFilter":
        """
        Args:
            b (BytesLike): the bytes to load as a Counting Bloom Filter
            hash_function (function): Hashing strategy function to use `hf(key, number)`
        Returns:
            CountingBloomFilter: A Counting Bloom Filter object
        """
        b = byte_view(b)  # count bytes, whatever the memoryview's format
        offset = cls._FOOTER_STRUCT.size
        est_els, els_added, fpr, n_hashes, n_bits = cls._parse_footer(cls._FOOTER_STRUCT, bytes(b[-1 * offset :]))
        # the smallest filter, so the array it allocates costs nothing to replace
        blm = cls(est_elements=1, false_positive_rate=0.5, hash_function=hash_function)
        blm._set_values(est_els, fpr, n_hashes, n_bits, hash_function)
        blm._check_data_size(len(b), offset)
        blm._els_added = els_added
        blm._parse_bloom_array(b, cls._IMPT_STRUCT.size * blm.bloom_length)
        return blm

    def __str__(self) -> str:
        """string representation of the counting bloom filter"""
        on_disk = "no" if self.is_on_disk is False else "yes"

        cnt = self._cnt_number_bits_set()
        total = sum(self._bloom)
        largest = max(self._bloom)
        largest_idx = (self._bloom).index(largest)
        fullness = cnt / self.number_bits
        els_added = total // self.number_hashes

        return (
            "CountingBloom:\n"
            f"\tbits: {self.number_bits}\n"
            f"\testimated elements: {self.estimated_elements}\n"
            f"\tnumber hashes: {self.number_hashes}\n"
            f"\tmax false positive rate: {self.false_positive_rate:.6f}\n"
            f"\telements added: {self.elements_added}\n"
            f"\tcurrent false positive rate: {self.current_false_positive_rate():.6f}\n"
            f"\tis on disk: {on_disk}\n"
            f"\tindex fullness: {fullness:.6}\n"
            f"\tmax index usage: {largest}\n"
            f"\tmax index id: {largest_idx}\n"
            f"\tcalculated elements: {els_added}\n"
        )

    def add(self, key: KeyT, num_els: int = 1) -> int:  # type: ignore
        """Add the key to the Counting Bloom Filter

        Args:
            key (str): The element to be inserted
            num_els (int): Number of times to insert the element
        Returns:
            int: Maximum number of insertions"""
        return self.add_alt(self.hashes(key), num_els)

    def add_alt(self, hashes: HashResultsT, num_els: int = 1) -> int:  # type: ignore
        """Add the element represented by hashes into the Counting Bloom Filter

        Args:
            hashes (list): A list of integers representing the key to insert
            num_els (int): Number of times to insert the element
        Returns:
            int: Maximum number of insertions
        Raises:
            ValueError: If num_els is negative"""
        if num_els < 0:
            raise ValueError("Counting Bloom Filter: num_els cannot be negative; use remove")
        # NOTE: an index is incremented each time it appears in the hashes, as in the C version
        #       (https://github.com/barrust/counting_bloom), capped at UINT32_T_MAX
        for k, times in self._index_counts(hashes).items():
            self._bloom[k] = min(self._bloom[k] + times * num_els, UINT32_T_MAX)
        self.elements_added = min(self.elements_added + num_els, UINT64_T_MAX)
        return self.check_alt(hashes)

    def check(self, key: KeyT) -> int:  # type: ignore
        """Check if the key is likely in the Counting Bloom Filter

        Args:
            key (str): The element to be checked
        Returns:
            int: Maximum number of insertions"""
        return self.check_alt(self.hashes(key))

    def check_alt(self, hashes: HashResultsT) -> int:  # type: ignore
        """Check if the element represented by hashes is in the Counting
        Bloom Filter

        Args:
            hashes (list): A list of integers representing the key to check
        Returns:
            int: Maximum number of insertions"""
        return min(self._bloom[hashes[i] % self._bloom_length] for i in range(self._number_hashes))

    def remove(self, key: KeyT, num_els: int = 1) -> int:
        """Remove the element from the counting bloom

        Args:
            key (str): The element to be removed
            num_els (int): Number of times to remove the element
        Returns:
            int: Maximum number of insertions after the removal"""
        return self.remove_alt(self.hashes(key), num_els)

    def remove_alt(self, hashes: HashResultsT, num_els: int = 1) -> int:
        """Remove the element represented by hashes from the Counting Bloom Filter

        Args:
            hashes (list): A list of integers representing the key to remove
            num_els (int): Number of times to remove the element
        Returns:
            int: Maximum number of insertions after the removal
        Raises:
            ValueError: If num_els is negative"""
        if num_els < 0:
            raise ValueError("Counting Bloom Filter: num_els cannot be negative; use add")

        counts = self._index_counts(hashes)
        # an index appearing more than once loses that many per removal, and indices at
        # UINT32_T_MAX are saturated and never change
        removable = [self._bloom[k] // times for k, times in counts.items() if self._bloom[k] < UINT32_T_MAX]
        if not removable:  # cannot remove if we have hit the max
            return UINT32_T_MAX
        to_remove = min(num_els, *removable)
        if to_remove == 0:
            return self.check_alt(hashes)

        for k, times in counts.items():
            if self._bloom[k] < UINT32_T_MAX:  # only remove if less than UINT32_T_MAX
                self._bloom[k] -= times * to_remove
        self.elements_added = max(self.elements_added - to_remove, 0)
        return self.check_alt(hashes)

    def intersection(self, second: "CountingBloomFilter") -> "CountingBloomFilter":  # type: ignore
        """Take the intersection of two Counting Bloom Filters

        Args:
            second (CountingBloomFilter): The Bloom Filter with which to take the intersection
        Returns:
            CountingBloomFilter: The new Counting Bloom Filter containing the intersection
        Raises:
            TypeError: When second is not a :class:`CountingBloomFilter`
            SimilarityError: When second has a different number of bits or hashes, or a different hash function
        Note:
            Each count is the smaller of the two counts, so an element added 3 times to one filter \
                and 5 times to the other is counted 3 times
        Note:
            The elements_added property will be set to the estimated number of unique elements \
                added as found in estimate_elements()"""
        if not _verify_not_type_mismatch(second):
            raise TypeError(MISMATCH_MSG)

        if self._verify_bloom_similarity(second) is False:
            raise SimilarityError("Counting Bloom Filters are not similar enough to calculate similarity")

        res = CountingBloomFilter(
            est_elements=self.estimated_elements,
            false_positive_rate=self.false_positive_rate,
            hash_function=self.hash_function,
        )

        for i in range(self.bloom_length):
            res.bloom[i] = min(self._bloom[i], second._bloom[i])
        res._els_added = res.estimate_elements()
        return res

    def jaccard_index(self, second: "CountingBloomFilter") -> float:  # type: ignore
        """Take the Jaccard Index of two Counting Bloom Filters

        Args:
            second (CountingBloomFilter): The Bloom Filter with which to take the jaccard index
        Returns:
            float: A numeric value between 0 and 1 where 1 is identical and 0 means completely different
        Raises:
            TypeError: When second is not a :class:`CountingBloomFilter`
            SimilarityError: When second has a different number of bits or hashes, or a different hash function
        Note:
            The Jaccard Index is based on the unique set of elements added and not the number of each element added"""
        if not _verify_not_type_mismatch(second):
            raise TypeError(MISMATCH_MSG)

        if self._verify_bloom_similarity(second) is False:
            raise SimilarityError("Counting Bloom Filters are not similar enough to calculate similarity")

        count_union = 0
        count_inter = 0
        for i in range(self.bloom_length):
            if self._bloom[i] > 0 or second._bloom[i] > 0:
                count_union += 1
            if self._bloom[i] > 0 and second._bloom[i] > 0:
                count_inter += 1
        if count_union == 0:
            return 1.0
        return count_inter / count_union

    def union(self, second: "CountingBloomFilter") -> "CountingBloomFilter":  # type:ignore
        """Return a new Counting Bloom Filter that contains the union of
        the two

        Args:
            second (CountingBloomFilter): The Counting Bloom Filter with which to calculate the union
        Returns:
            CountingBloomFilter: The new Counting Bloom Filter containing the union
        Raises:
            TypeError: When second is not a :class:`CountingBloomFilter`
            SimilarityError: When second has a different number of bits or hashes, or a different hash function
        Note:
            The elements_added property will be set to the estimated number of unique elements added as \
                found in estimate_elements()"""
        if not _verify_not_type_mismatch(second):
            raise TypeError(MISMATCH_MSG)

        if self._verify_bloom_similarity(second) is False:
            raise SimilarityError("Counting Bloom Filters are not similar enough to calculate similarity")

        res = CountingBloomFilter(
            est_elements=self.estimated_elements,
            false_positive_rate=self.false_positive_rate,
            hash_function=self.hash_function,
        )
        for i in range(self.bloom_length):
            tmp = self._bloom[i] + second._bloom[i]
            res._bloom[i] = min(tmp, UINT32_T_MAX)
        res._els_added = res.estimate_elements()
        return res

    def _cnt_number_bits_set(self) -> int:
        """calculate the total number of set bits in the bloom"""
        return self.bloom_length - self._bloom.count(0)

    def _index_counts(self, hashes: HashResultsT) -> Counter:
        """Counter: how many times each index appears in the first `number_hashes` hashes"""
        return Counter(hashes[i] % self._bloom_length for i in range(self._number_hashes))
