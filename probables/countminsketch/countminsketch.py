"""Count-Min Sketch, Heavy Hitters, and Stream Threshold, python implementations
License: MIT
Author: Tyler Barrus (barrust@gmail.com)
URL: https://github.com/barrust/count-min-sketch
"""

import math
from array import array
from io import BytesIO, IOBase
from mmap import mmap
from numbers import Number
from pathlib import Path
from struct import Struct
from struct import error as StructError

from probables.constants import INT32_T_MAX, INT32_T_MIN, INT64_T_MAX, INT64_T_MIN
from probables.exceptions import CountMinSketchError, InitializationError, NotSupportedError
from probables.hashes import HashFuncT, HashResultsT, KeyT, default_fnv_1a
from probables.utilities import BytesLike, MMap, byte_view, is_valid_file, resolve_path


def _c_div(num: int, den: int) -> int:
    """int: `num / den` rounded toward zero, like C integer division (`//` rounds down)"""
    quotient = abs(num) // abs(den)
    return -quotient if (num < 0) != (den < 0) else quotient


class CountMinSketch:
    """Simple Count-Min Sketch implementation for use in python;
    It can read and write the same format as the c version
    (https://github.com/barrust/count-min-sketch)

    Args:
        width (int): The width of the count-min sketch
        depth (int): The depth of the count-min sketch
        confidence (float): The level of confidence desired
        error_rate (float): The desired error rate
        filepath (str): Path to file to load
        hash_function (function): Hashing strategy function to use `hf(key, number)`
    Returns:
        CountMinSketch: A Count-Min Sketch object

    Note:
        Initialization order of operations:
            1) From file
            2) Width and depth
            3) Confidence and error rate
    Note:
        Default query type is `min`
    Note:
        For width and depth, width may realistically be in the thousands while depth \
            is in the single digit to teens"""

    __slots__ = (
        "__width",
        "__depth",
        "__confidence",
        "__error_rate",
        "__elements_added",
        "__query_method",
        "_bins",
        "_hash_function",
    )

    def __init__(
        self,
        width: int | None = None,
        depth: int | None = None,
        *,
        confidence: float | None = None,
        error_rate: float | None = None,
        filepath: str | Path | None = None,
        hash_function: HashFuncT | None = None,
    ) -> None:
        """default initialization function"""
        # default values
        self.__width = 0
        self.__depth = 0
        self.__confidence = 0.0
        self.__error_rate = 0.0
        self.__elements_added = 0
        self.__query_method = self.__min_query

        if filepath is not None:
            if not is_valid_file(filepath):
                raise InitializationError(f"{self.__class__.__name__}: failed to load provided file")
            filepath = resolve_path(filepath)
            self.__load(filepath)
        else:
            if width is not None and depth is not None:
                valid_prms = all(
                    isinstance(val, Number) and math.isfinite(val) and val >= 1  # type: ignore[arg-type]
                    for val in (width, depth)
                )
                if not valid_prms:
                    msg = "CountMinSketch: width and depth must be greater than 0"
                    raise InitializationError(msg)
                self.__width = int(width)
                self.__depth = int(depth)
                self.__confidence = 1 - (1 / math.pow(2, self.depth))
                self.__error_rate = 2 / self.width
            elif confidence is not None and error_rate is not None:
                valid_prms = (
                    isinstance(confidence, Number)
                    and 0 < confidence < 1
                    and isinstance(error_rate, Number)
                    and math.isfinite(error_rate)  # an infinite error rate gave a width of 0
                    and error_rate > 0
                )
                if not valid_prms:
                    msg = "CountMinSketch: confidence must be between 0 and 1, and error rate greater than 0"
                    raise InitializationError(msg)
                self.__confidence = confidence
                self.__error_rate = error_rate
                self.__width = math.ceil(2 / error_rate)
                numerator = -1 * math.log(1 - confidence)
                # at least one row: a confidence too small to change 1 - confidence would give 0
                self.__depth = max(1, math.ceil(numerator / 0.6931471805599453))

            else:
                msg = (
                    "Must provide one of the following to initialize the "
                    "Count-Min Sketch:\n"
                    "    A file to load,\n"
                    "    The width and depth,\n"
                    "    OR confidence and error rate"
                )
                raise InitializationError(msg)
            self._bins = array("i", [0]) * (self.width * self.depth)

        if hash_function is None:
            self._hash_function = default_fnv_1a
        else:
            self._hash_function = hash_function  # type: ignore

    __FOOTER_STRUCT = Struct("IIq")
    __BASIC_BIN_STRUCT = Struct("i")

    def __str__(self) -> str:
        """string representation of the count min sketch"""
        msg = (
            "Count-Min Sketch:\n\tWidth: {0}\n\tDepth: {1}\n\tConfidence: {2}\n\tError Rate: {3}\n\tElements Added: {4}"
        )
        return msg.format(
            self.width,
            self.depth,
            self.confidence,
            self.error_rate,
            self.elements_added,
        )

    def __contains__(self, key: KeyT) -> bool:
        """setup the `in` keyword; True when the estimated count is positive"""
        return self.check(key) > 0

    def __bytes__(self) -> bytes:
        """Export countmin-sketch to `bytes`"""
        with BytesIO() as f:
            self.export(f)
            return f.getvalue()

    @classmethod
    def frombytes(cls, b: BytesLike, *, hash_function: HashFuncT | None = None) -> "CountMinSketch":
        """
        Args:
            b (BytesLike): The bytes to load as a Count-Min Sketch
            hash_function (function): Hashing strategy function to use `hf(key, number)`
        Returns:
            CountMinSketch: A count-min sketch object
        """
        b = byte_view(b)  # count bytes, whatever the memoryview's format
        # build the calling class (so a CountMeanSketch keeps its query type) at the smallest size,
        # as parsing replaces the bins
        cms = cls(width=1, depth=1, hash_function=hash_function)
        cms._parse_bytes(b)
        return cms

    @property
    def width(self) -> int:
        """int: The width of the count-min sketch

        Note:
            Not settable"""
        return self.__width

    @property
    def depth(self) -> int:
        """int: The depth of the count-min sketch

        Note:
            Not settable"""
        return self.__depth

    @property
    def confidence(self) -> float:
        """float: The confidence of the count-min sketch

        Note:
            Not settable"""
        return self.__confidence

    @property
    def error_rate(self) -> float:
        """float: The error rate of the count-min sketch

        Note:
            Not settable"""
        return self.__error_rate

    @property
    def elements_added(self) -> int:
        """int: The number of elements added to the count-min sketch

        Note:
            Not settable"""
        return self.__elements_added

    @property
    def query_type(self) -> str:
        """str: The name of the query type being used: 'min', 'mean' or 'mean-min'

        Note:
            It can be set to 'min' (or None), 'mean' or 'mean-min', in any case. HeavyHitters and
            StreamThreshold cannot change it, since their tracked counts depend on it"""
        if self.__query_method == self.__mean_query:
            return "mean"
        if self.__query_method == self.__mean_min_query:
            return "mean-min"
        return "min"

    @query_type.setter
    def query_type(self, val: str | None):
        """set to min query Options='min' (or None), 'mean', 'mean-min'
        setting to mean is converting to a Count-Mean Sketch
        setting to mean-min is converting to a Count-Mean-Min Sketch

        Raises:
            ValueError: For any other value (it fell back to 'min', hiding typos)"""
        val = self._normalize_query_type(val)
        if val == "mean":
            self.__query_method = self.__mean_query
        elif val == "mean-min":
            self.__query_method = self.__mean_min_query
        else:
            self.__query_method = self.__min_query

    @staticmethod
    def _normalize_query_type(val: str | None) -> str:
        """str: the query type for `val` ('min' for None), or raise ValueError"""
        if val is None:
            return "min"
        query = val.lower() if isinstance(val, str) else val
        if query not in ("min", "mean", "mean-min"):
            raise ValueError(f"Count-Min Sketch: query_type must be 'min', 'mean' or 'mean-min', not {val!r}")
        return query

    def clear(self) -> None:
        """Reset the count-min sketch to an empty state"""
        self.__elements_added = 0
        self._bins[:] = array("i", [0]) * (self.width * self.depth)

    def hashes(self, key: KeyT, depth: int | None = None) -> HashResultsT:
        """Return the hashes based on the provided key

        Args:
            key (str): The element to hash
            depth (int): Number of permutations of the hash to generate; if None, generate `depth`

        Returns:
            List(int): A list of the hashes for the key in int form"""
        return self._hash_function(key, self.depth if depth is None else depth)

    def add(self, key: KeyT, num_els: int = 1) -> int:
        """Insert the element `key` into the count-min sketch

        Args:
            key (str): The element to insert
            num_els (int): The number of times to insert the element
        Returns:
            int: The number of times the element was likely inserted after the insertion"""
        return self.add_alt(self.hashes(key), num_els)

    def add_alt(self, hashes: HashResultsT, num_els: int = 1) -> int:
        """Insert an element by using the hash representation

        Args:
            hashes (list): The hashes representing the element to insert
            num_els (int): The number of times to insert the element
        Returns:
            int: The number of times the element was likely inserted after the insertion"""
        return self.__update(hashes, num_els)

    def remove(self, key: KeyT, num_els: int = 1) -> int:
        """Remove element 'key' from the count-min sketch

        Args:
            key (str): The element to remove
            num_els (int): The number of times to remove the element
        Returns:
            int: The number of times the element was likely inserted after the removal"""
        return self.remove_alt(self.hashes(key), num_els)

    def remove_alt(self, hashes: HashResultsT, num_els: int = 1) -> int:
        """Remove an element by using the hash representation

        Args:
            hashes (list): The hashes representing the element to remove
            num_els (int): The number of times to remove the element
        Returns:
            int: The number of times the element was likely inserted after the removal"""
        return self.__update(hashes, -num_els)

    def check(self, key: KeyT) -> int:
        """Check number of times element 'key' is in the count-min sketch

        Args:
            key (str): The key to check the number of times inserted
        Returns:
            int: The number of times the element was likely inserted"""
        return self.check_alt(self.hashes(key))

    def check_alt(self, hashes: HashResultsT) -> int:
        """Check the count-min sketch for an element by using the hash representation

        Args:
            hashes (list): The hashes representing the element to check
        Returns:
            int: The number of times the element was likely inserted"""
        bins = self._bins_for(hashes)
        return self.__query_method([self._bins[i] for i in bins])

    def _bins_for(self, hashes: HashResultsT) -> list[int]:
        """list(int): the bin in each row for the hashes of an element

        Raises:
            CountMinSketchError: If there is not exactly one hash per row (`depth` hashes)"""
        if len(hashes) != self.depth:
            msg = f"Count-Min Sketch: expected {self.depth} hashes (one per row), got {len(hashes)}"
            raise CountMinSketchError(msg)
        return [(val % self.width) + (i * self.width) for i, val in enumerate(hashes)]

    def export(self, file: Path | str | IOBase | mmap) -> None:
        """Export the count-min sketch to disk

        Args:
            file (str|Path|IOBase|mmap): The file or filepath to which the count-min sketch will be written"""
        if not isinstance(file, IOBase | mmap):
            file = resolve_path(file)
            with open(file, "wb") as filepointer:
                self.export(filepointer)  # type: ignore
        else:
            # write out the bins
            self._bins.tofile(file)  # type: ignore
            file.write(self.__FOOTER_STRUCT.pack(self.width, self.depth, self.elements_added))

    def join(self, second: "CountMinSketch") -> None:
        """Join two count-min sketches into a single count-min sketch; the
        calling count-min sketch will have the resulting combined data

        Args:
            second (CountMinSketch): The count-min sketch to merge
        Raises:
            TypeError: When second is not either a :class:`CountMinSketch`,:class:`CountMeanSketch` \
                or :class:`CountMeanMinSketch`
            CountMinSketchError: Raised when the count-min sketches are not of the same dimensions or use \
                different hash functions
        Note:
            The calling count-min sketch will contain the combined data
            once complete
        """
        if not isinstance(second, (CountMinSketch)):
            msg = f"Unable to merge a count-min sketch with {type(second)}"
            raise TypeError(msg)
        if (
            (self.width != second.width)
            or (self.depth != second.depth)
            or (self.hashes("test") != second.hashes("test"))
        ):
            raise CountMinSketchError("Unable to merge as the count-min sketches are mismatched")

        size = self.width * self.depth
        for i in range(size):
            if self._bins[i] == INT32_T_MIN or self._bins[i] == INT32_T_MAX:
                continue
            if second._bins[i] == INT32_T_MIN or second._bins[i] == INT32_T_MAX:
                # the other count is saturated (its true value is unknown), so the sum is too
                self._bins[i] = second._bins[i]
                continue
            tmp_els = self._bins[i] + second._bins[i]

            if tmp_els > INT32_T_MAX:
                self._bins[i] = INT32_T_MAX
            elif tmp_els < INT32_T_MIN:
                self._bins[i] = INT32_T_MIN
            else:
                self._bins[i] = tmp_els

        # handle adding and removing elements added including handling overflow
        self.__elements_added += second.elements_added

        if self.elements_added > INT64_T_MAX:
            self.__elements_added = INT64_T_MAX
        elif self.elements_added < INT64_T_MIN:
            self.__elements_added = INT64_T_MIN

    def __update(self, hashes: HashResultsT, num_els: int) -> int:
        """Add num_els (negative to remove) to each row's bin, saturating at the int32 limits

        A saturated bin (its true value is unknown) never changes, as in `join` and the C version.
        Every new value is calculated and clamped before any is written, so a count that would
        pass a limit (num_els can be negative for either) cannot leave rows partly updated."""
        bins = self._bins_for(hashes)
        counts = self._bins
        vals = [counts[x] + num_els for x in bins]
        # only a bin already at a limit, or one that reaches it, needs the slower per-bin update
        low = INT32_T_MIN + max(num_els, 0)
        high = INT32_T_MAX + min(num_els, 0)
        if min(vals) <= low or max(vals) >= high:
            vals = [self.__saturating_add(counts[x], num_els) for x in bins]
        for idx, val in zip(bins, vals, strict=True):
            counts[idx] = val

        elements_added = self.__elements_added + num_els
        if elements_added > INT64_T_MAX:
            elements_added = INT64_T_MAX
        elif elements_added < INT64_T_MIN:
            elements_added = INT64_T_MIN
        self.__elements_added = elements_added
        return self.__query_method(vals)

    @staticmethod
    def __saturating_add(count: int, num_els: int) -> int:
        """int: `count + num_els` kept within the int32 limits; a count already at a limit stays there"""
        if count in (INT32_T_MIN, INT32_T_MAX):
            return count
        return max(INT32_T_MIN, min(count + num_els, INT32_T_MAX))

    def __load(self, file: Path | str | IOBase | mmap):
        """load the count-min sketch from file"""
        if not isinstance(file, IOBase | mmap):
            file = resolve_path(file)
            with MMap(file) as filepointer:
                self.__load(filepointer)
        else:
            self._parse_bytes(file)  # type: ignore

    @classmethod
    def _parse_footer(cls, file: BytesLike) -> tuple[int, int, int]:
        """return width, depth and elements added, in that order"""
        offset = cls.__FOOTER_STRUCT.size
        try:
            width, depth, elements_added = cls.__FOOTER_STRUCT.unpack_from(bytes(file[-1 * offset :]))
        except StructError as ex:
            raise InitializationError(f"{cls.__name__}: the data is too short to hold a footer") from ex
        return width, depth, elements_added

    def _parse_bytes(self, file: BytesLike):
        """parse bytes or a mapped file to setup the CountMin-Sketch"""
        width, depth, els_added = self._parse_footer(file)
        expected = self.__BASIC_BIN_STRUCT.size * width * depth + self.__FOOTER_STRUCT.size
        if width < 1 or depth < 1 or len(file) != expected:
            msg = f"{self.__class__.__name__}: the data is {len(file)} bytes, but its footer describes {expected}"
            raise InitializationError(msg)
        self.__width = width
        self.__depth = depth
        self.__elements_added = els_added
        self.__confidence = 1 - (1 / math.pow(2, self.depth))
        self.__error_rate = 2 / self.width

        offset = self.__BASIC_BIN_STRUCT.size * self.width * self.depth
        self._bins = array("i", bytes(file[:offset]))

    @staticmethod
    def __min_query(results: HashResultsT) -> int:
        """generate the min query"""
        return min(results)

    def __mean_query(self, results: HashResultsT) -> int:
        """generate the mean query"""
        return _c_div(sum(results), self.depth)

    def __mean_min_query(self, results: HashResultsT) -> int:
        """generate the mean-min query; the same arithmetic as the C library, so both give the same estimate"""
        meanmin = []
        for t_bin in results:
            if self.width == 1:  # no other columns to estimate the noise from
                meanmin.append(t_bin)
                continue
            meanmin.append(t_bin - _c_div(self.elements_added - t_bin, self.width - 1))
        meanmin.sort()
        if self.depth % 2 == 0:
            res = _c_div(meanmin[self.depth // 2] + meanmin[self.depth // 2 - 1], 2)
        else:
            res = meanmin[self.depth // 2]
        return min(max(res, INT32_T_MIN), INT32_T_MAX)  # the median can be outside the range of a bin


class CountMeanSketch(CountMinSketch):
    """Simple Count-Mean Sketch implementation for use in python;
    It can read and write the same format as the c version
    (https://github.com/barrust/count-min-sketch)

    Args:
        width (int): The width of the count-min sketch
        depth (int): The depth of the count-min sketch
        confidence (float): The level of confidence desired
        error_rate (float): The desired error rate
        filepath (str): Path to file to load
        hash_function (function): Hashing strategy function to use `hf(key, number)`
    Returns:
        CountMeanSketch: A Count-Mean Sketch object
    Note:
        Initialization order of operations:
            1) From file
            2) Width and depth
            3) Confidence and error rate
    Note:
        Default query type is `mean`
    Note:
        For width and depth, width may realistically be in the thousands while depth is \
            in the single digit to teens"""

    def __init__(
        self,
        width: int | None = None,
        depth: int | None = None,
        *,
        confidence: float | None = None,
        error_rate: float | None = None,
        filepath: str | Path | None = None,
        hash_function: HashFuncT | None = None,
    ) -> None:
        super().__init__(
            width, depth, confidence=confidence, error_rate=error_rate, filepath=filepath, hash_function=hash_function
        )
        self.query_type = "mean"


class CountMeanMinSketch(CountMinSketch):
    """Simple Count-Mean-Min Sketch implementation for use in python;
    It can read and write the same format as the c version
    (https://github.com/barrust/count-min-sketch)

    Args:
        width (int): The width of the count-min sketch
        depth (int): The depth of the count-min sketch
        confidence (float): The level of confidence desired
        error_rate (float): The desired error rate
        filepath (str): Path to file to load
        hash_function (function): Hashing strategy function to use `hf(key, number)`
    Returns:
        CountMeanMinSketch: A Count-Mean-Min Sketch object
    Note:
        Initialization order of operations:
            1) From file
            2) Width and depth
            3) Confidence and error rate
    Note:
        Default query type is `mean-min`
    Note:
        For width and depth, width may realistically be in the thousands while depth is \
            in the single digit to teens"""

    def __init__(
        self,
        width: int | None = None,
        depth: int | None = None,
        *,
        confidence: float | None = None,
        error_rate: float | None = None,
        filepath: str | Path | None = None,
        hash_function: HashFuncT | None = None,
    ) -> None:
        super().__init__(
            width, depth, confidence=confidence, error_rate=error_rate, filepath=filepath, hash_function=hash_function
        )
        self.query_type = "mean-min"


class HeavyHitters(CountMinSketch):
    """Find and track those elements that are the most common, or heavy
    hitters

    Args:
        num_hitters (int): The maximum number of distinct elements to track
        width (int): The width of the count-min sketch
        depth (int): The depth of the count-min sketch
        confidence (float): The level of confidence desired
        error_rate (float): The desired error rate
        filepath (str): Path to file to load
        hash_function (function): Hashing strategy function to use `hf(key, number)`
    Returns:
        HeavyHitters: A Heavy Hitters object
    Note:
        Initialization order of operations:
            1) From file
            2) Width and depth
            3) Confidence and error rate
    Note:
        Default query type is `min`
    Note:
        For width and depth, width may realistically be in the thousands while depth is \
            in the single digit to teens
    Note:
        Exports (`export()`, `bytes()`) save only the counts, in the same format as the \
            C version; the tracked heavy hitters are not saved. After loading, \
            `heavy_hitters` is empty and fills again as elements are added, and \
            `num_hitters` must be given again"""

    __slots__ = ["__top_x", "__top_x_size", "__num_hitters", "__smallest"]

    def __init__(
        self,
        num_hitters: int = 100,
        width: int | None = None,
        depth: int | None = None,
        *,
        confidence: float | None = None,
        error_rate: float | None = None,
        filepath: str | Path | None = None,
        hash_function: HashFuncT | None = None,
    ) -> None:
        if isinstance(num_hitters, bool) or not isinstance(num_hitters, int) or num_hitters < 1:
            msg = "HeavyHitters: num_hitters must be an integer greater than 0"
            raise InitializationError(msg)
        super().__init__(
            width, depth, confidence=confidence, error_rate=error_rate, filepath=filepath, hash_function=hash_function
        )
        self.__top_x = {}  # type: ignore
        self.__top_x_size = 0
        self.__num_hitters = num_hitters
        self.__smallest = 0

    @classmethod
    def frombytes(  # type: ignore
        cls, b: BytesLike, *, num_hitters: int = 100, hash_function: HashFuncT | None = None
    ) -> "HeavyHitters":
        """
        Args:
            b (BytesLike): The bytes to load as a HeavyHitters
            num_hitters (int): The maximum number of distinct elements to track
            hash_function (function): Hashing strategy function to use `hf(key, number)`
        Returns:
            HeavyHitters: A HeavyHitters object
        """
        b = byte_view(b)  # count bytes, whatever the memoryview's format
        # the smallest sketch, as parsing replaces the bins
        hh = cls(width=1, depth=1, num_hitters=num_hitters, hash_function=hash_function)
        hh._parse_bytes(b)
        return hh

    def __str__(self) -> str:
        """heavy hitters string rep"""
        msg = super().__str__()
        return (
            f"Heavy Hitters {msg}\n"
            f"\tNumber Hitters: {self.number_heavy_hitters}\n"
            f"\tNumber Recorded: {self.__top_x_size}"
        )

    @property
    def query_type(self) -> str:
        """str: The name of the query type being used; it cannot be changed"""
        return CountMinSketch.query_type.fget(self)  # type: ignore[attr-defined]

    @query_type.setter
    def query_type(self, val: str | None):
        """Raises NotSupportedError for a different query type: the tracked counts were computed with this one"""
        if self._normalize_query_type(val) != self.query_type:
            msg = f"{self.__class__.__name__}: the query type cannot change, as the tracked counts depend on it"
            raise NotSupportedError(msg)

    @property
    def heavy_hitters(self) -> dict[str, int]:
        """dict: Return the heavy hitters, or most common elements

        Note:
            Not settable; a copy, so changing it does not change the sketch"""
        return dict(self.__top_x)

    @property
    def number_heavy_hitters(self) -> int:
        """int: Return the maximum number of heavy hitters being tracked

        Note:
            Not settable"""
        return self.__num_hitters

    def add(self, key: str, num_els: int = 1) -> int:  # type: ignore
        """Add element to heavy hitters

        Args:
            key (str): The element to add
            num_els (int): The number of instances to add
        Returns:
            int: Number of times key has been inserted
        Note:
            Override function"""
        return self.add_alt(key, self.hashes(key), num_els)

    def add_alt(self, key: str, hashes: HashResultsT, num_els: int = 1) -> int:  # type: ignore
        """Add the element `key` represented as hashes to the HeavyHitters
        object (hence the different signature on the function!)

        Args:
            key (str): The element to add
            hashes (list): The list of integers representing the key to insert
            num_els (int): The number of instances to add
        Returns:
            int: Number of times key has been inserted
        Raises:
            NotSupportedError: If num_els is negative; lowering a count is a removal, which the \
                heavy hitters cannot track
        Note:
            Different key signature than the normal :class:`CountMinSketch`
        Note:
            Override function"""
        if num_els < 0:
            raise NotSupportedError("HeavyHitters: num_els cannot be negative, as removing is not supported")
        res = super().add_alt(hashes, num_els)

        # Update the heavy hitters. Once full, __smallest is a lower bound on the smallest tracked
        # count: counts only grow, so updating a tracked key never needs a scan, and a new key
        # that is not above the bound cannot be one of the heavy hitters.
        top_x = self.__top_x
        if key in top_x:  # already tracked: update it
            top_x[key] = res
        elif self.__top_x_size < self.__num_hitters:  # still have room
            top_x[key] = res
            self.__top_x_size = len(top_x)
            if self.__top_x_size == self.__num_hitters:
                self.__smallest = min(top_x.values())
        elif res > self.__smallest:  # may be larger than the smallest tracked count
            smallest_key = min(top_x, key=top_x.get)  # type: ignore
            smallest = top_x[smallest_key]
            if res > smallest:  # replace it; the counts left are all at least `smallest`
                del top_x[smallest_key]
                top_x[key] = res
            self.__smallest = smallest
        return res

    def remove_alt(self, hashes: HashResultsT, num_els: int = 1):
        """Remove element based on hashes provided; not supported in
        heavy hitters

        Raises:
            NotSupportedError: This function is not supported by the HeavyHitters class
        Note:
            Override function"""
        msg = (
            "Unable to remove elements in the HeavyHitters "
            "class as it is an unsupported action (and does not "
            "make sense)!"
        )
        raise NotSupportedError(msg)

    def clear(self) -> None:
        """Clear out the heavy hitters!"""
        super().clear()
        self.__top_x = {}
        self.__top_x_size = 0
        self.__smallest = 0

    def join(self, second: "HeavyHitters"):  # type: ignore
        """Join is not supported by HeavyHitters

        Raises:
            NotSupportedError: This functionality is currently not supported"""
        msg = "Joining is not supported for heavy hitters"
        raise NotSupportedError(msg)


class StreamThreshold(CountMinSketch):
    """Find and track those elements that are above a certain threshold

    Args:
        threshold (int): The threshold at or above which an element will be tracked
        width (int): The width of the count-min sketch
        depth (int): The depth of the count-min sketch
        confidence (float): The level of confidence desired
        error_rate (float): The desired error rate
        filepath (str): Path to file to load
        hash_function (function): Hashing strategy function to use `hf(key, number)`
    Returns:
        StreamThreshold: A Stream Threshold object
    Note:
        Initialization order of operations:
            1) From file
            2) Width and depth
            3) Confidence and error rate
    Note:
        Default query type is `min`
    Note:
        For width and depth, width may realistically be in the thousands while depth is \
            in the single digit to teens
    Note:
        Exports (`export()`, `bytes()`) save only the counts, in the same format as the \
            C version; the tracked elements are not saved. After loading, \
            `meets_threshold` is empty and fills again as elements are added or removed, and \
            `threshold` must be given again"""

    __slots__ = ["__threshold", "__meets_threshold"]

    def __init__(
        self,
        threshold: int = 100,
        width: int | None = None,
        depth: int | None = None,
        *,
        confidence: float | None = None,
        error_rate: float | None = None,
        filepath: str | Path | None = None,
        hash_function: HashFuncT | None = None,
    ) -> None:
        if isinstance(threshold, bool) or not isinstance(threshold, int):
            raise InitializationError("StreamThreshold: threshold must be an integer")
        super().__init__(
            width, depth, confidence=confidence, error_rate=error_rate, filepath=filepath, hash_function=hash_function
        )
        self.__threshold = threshold
        self.__meets_threshold = {}  # type: ignore

    @classmethod
    def frombytes(  # type: ignore
        cls, b: BytesLike, *, threshold: int = 100, hash_function: HashFuncT | None = None
    ) -> "StreamThreshold":
        """
        Args:
            b (BytesLike): The bytes to load as a StreamThreshold
            threshold (int): The threshold at or above which an element will be tracked
            hash_function (function): Hashing strategy function to use `hf(key, number)`
        Returns:
            StreamThreshold: A StreamThreshold object
        """
        b = byte_view(b)  # count bytes, whatever the memoryview's format
        # the smallest sketch, as parsing replaces the bins
        st = cls(width=1, depth=1, threshold=threshold, hash_function=hash_function)
        st._parse_bytes(b)
        return st

    def __str__(self) -> str:
        """stream threshold string rep"""
        msg = super().__str__()
        return (
            f"Stream Threshold {msg}\n"
            f"\tThreshold: {self.threshold}\n"
            f"\tNumber Meeting Threshold: {len(self.__meets_threshold)}"
        )

    @property
    def query_type(self) -> str:
        """str: The name of the query type being used; it cannot be changed"""
        return CountMinSketch.query_type.fget(self)  # type: ignore[attr-defined]

    @query_type.setter
    def query_type(self, val: str | None):
        """Raises NotSupportedError for a different query type: the tracked counts were computed with this one"""
        if self._normalize_query_type(val) != self.query_type:
            msg = f"{self.__class__.__name__}: the query type cannot change, as the tracked counts depend on it"
            raise NotSupportedError(msg)

    @property
    def meets_threshold(self) -> dict[str, int]:
        """dict: Those keys that met the required threshold, with their count, when they were last added or removed

        Note:
            Not settable; a copy, so changing it does not change the sketch
        Note:
            A snapshot: other keys that share a key's bins can change its estimate later, in either direction,
            without updating it here. Use `check(key)` for the current estimate"""
        return dict(self.__meets_threshold)

    @property
    def threshold(self) -> int:
        """int: The threshold at which a key is tracked"""
        return self.__threshold

    def clear(self) -> None:
        """Clear out the stream threshold!"""
        super().clear()
        self.__meets_threshold = {}

    def add(self, key: str, num_els: int = 1) -> int:  # type: ignore
        """Add the element for key into the data structure

        Args:
            key (str): The element to add
            num_els (int): The number of instances to add
        Returns:
            int: Number of times key has been inserted
        Note:
            Override function"""
        return self.add_alt(key, self.hashes(key), num_els)

    def add_alt(self, key: str, hashes: HashResultsT, num_els: int = 1) -> int:  # type: ignore
        """Add the element for key into the data structure

        Args:
            key (str): The element to add
            hashes (list): The list of integers representing the key to insert
            num_els (int): The number of instances to add
        Returns:
            int: Number of times key has been inserted
        Note:
            Different key signature than the normal :class:`CountMinSketch`
        Note:
            Override function"""
        res = super().add_alt(hashes, num_els)
        if res >= self.__threshold:
            self.__meets_threshold[key] = res
        else:  # a negative num_els can drop a tracked key below the threshold
            self.__meets_threshold.pop(key, None)
        return res

    def remove(self, key: str, num_els: int = 1) -> int:  # type: ignore
        """Remove element 'key' from the count-min sketch

        Args:
            key (str): The element to remove
            num_els (int): The number of times to remove the element
        Returns:
            int: The number of times the element was likely inserted after the removal
        Note:
            Override function"""
        return self.remove_alt(key, self.hashes(key), num_els)

    def remove_alt(self, key: str, hashes: HashResultsT, num_els: int = 1) -> int:  # type: ignore
        """Remove an element by using the hash representation

        Args:
            key (str): The key that the hashes represent
            hashes (list): The hashes representing the element to remove
            num_els (int): The number of times to remove the element
        Returns:
            int: The number of times the element was likely inserted after the removal
        Note:
            Different key signature than the normal :class:`CountMinSketch`
        Note:
            Override function"""
        res = super().remove_alt(hashes, num_els)
        if res < self.__threshold:
            self.__meets_threshold.pop(key, None)
        else:
            self.__meets_threshold[key] = res
        return res

    def join(self, second: "StreamThreshold"):  # type: ignore
        """Join is not supported by StreamThreshold

        Raises:
            NotSupportedError: This functionality is currently not supported"""
        msg = "Joining is not supported for stream threshold"
        raise NotSupportedError(msg)
