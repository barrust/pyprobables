"""pyprobables module"""

from probables.blooms import (
    BloomFilter,
    BloomFilterOnDisk,
    CountingBloomFilter,
    ExpandingBloomFilter,
    RotatingBloomFilter,
)
from probables.countminsketch import CountMeanMinSketch, CountMeanSketch, CountMinSketch, HeavyHitters, StreamThreshold
from probables.cuckoo import CountingCuckooFilter, CuckooFilter
from probables.exceptions import (
    CountMinSketchError,
    CuckooFilterFullError,
    InitializationError,
    NotSupportedError,
    ProbablesBaseException,
    QuotientFilterError,
    RotatingBloomFilterError,
    SimilarityError,
)
from probables.hyperloglog import HyperLogLog, HyperLogLogPlusPlus
from probables.quotientfilter import (
    CountingQuotientFilter,
    CountingQuotientFilterOnDisk,
    QuotientFilter,
    QuotientFilterOnDisk,
)
from probables.utilities import Bitarray

__author__ = "Tyler Barrus"
__maintainer__ = "Tyler Barrus"
__email__ = "barrust@gmail.com"
__license__ = "MIT"
__version__ = "0.7.4"
__credits__: list[str] = []
__url__ = "https://github.com/barrust/pyprobables"
__bugtrack_url__ = "https://github.com/barrust/pyprobables/issues"

__all__ = [
    "BloomFilter",
    "BloomFilterOnDisk",
    "CountingBloomFilter",
    "CountMinSketch",
    "CountMeanSketch",
    "CountMeanMinSketch",
    "HeavyHitters",
    "StreamThreshold",
    "CuckooFilter",
    "CountingCuckooFilter",
    "HyperLogLog",
    "HyperLogLogPlusPlus",
    "InitializationError",
    "NotSupportedError",
    "ProbablesBaseException",
    "CuckooFilterFullError",
    "ExpandingBloomFilter",
    "RotatingBloomFilter",
    "RotatingBloomFilterError",
    "QuotientFilter",
    "CountingQuotientFilter",
    "QuotientFilterOnDisk",
    "CountingQuotientFilterOnDisk",
    "Bitarray",
    "SimilarityError",
    "CountMinSketchError",
    "QuotientFilterError",
]
