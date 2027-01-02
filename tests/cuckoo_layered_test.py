#!/usr/bin/env python
"""Tests for the cuckoo filter bucket layout, layered expansion, and export format"""

import os
import random
import sys
import unittest
from collections import Counter
from pathlib import Path

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))

from probables import (  # noqa: E402
    CountingCuckooFilter,
    CuckooFilter,
    CuckooFilterFullError,
    InitializationError,
)
from probables.cuckoo._layer import CuckooLayer  # noqa: E402
from probables.hashes import fnv_1a, fnv_1a_32  # noqa: E402
from tests.utilities import NamedTemporaryFile, fixed_cuckoo_seed  # noqa: E402

DELETE_TEMP_FILES = True

# these tests depend on where keys land, so they use seed 0 (the layout without a seed); see cuckoo_seed_test.py
_FIXED_SEED = fixed_cuckoo_seed()


def setUpModule():
    _FIXED_SEED.start()


def tearDownModule():
    _FIXED_SEED.stop()


def random_keys(seed: int, count: int, prefix: str = "k") -> list[str]:
    rng = random.Random(seed)
    return [f"{prefix}{rng.getrandbits(64):016x}" for _ in range(count)]


def locate(cko: CuckooFilter, key: str) -> tuple[int, int, int]:
    """the fingerprint and buckets of a key in the first table"""
    hash_val = cko._key_hash(key)
    return cko._layers[0].locate(cko._index_hash(hash_val))


def same_fingerprint_pair(cko: CuckooFilter) -> tuple[str, str]:
    """find two keys with the same fingerprint in the first table"""
    seen: dict[int, str] = {}
    i = 0
    while True:
        key = f"user-{i}"
        fingerprint, _, _ = locate(cko, key)
        if fingerprint in seen:
            return seen[fingerprint], key
        seen[fingerprint] = key
        i += 1


class TestCuckooRegression(unittest.TestCase):
    """Regression tests: the buckets depended only on the fingerprint"""

    def test_same_fingerprint_different_buckets(self):
        """keys sharing a fingerprint should not share buckets or entries"""
        cko = CuckooFilter.init_error_rate(0.001)
        key_1, key_2 = same_fingerprint_pair(cko)
        info_1 = locate(cko, key_1)
        info_2 = locate(cko, key_2)
        self.assertEqual(info_1[0], info_2[0])
        self.assertNotEqual(info_1[1:], info_2[1:])

        cko.add(key_1)
        self.assertFalse(cko.check(key_2))
        cko.add(key_2)
        self.assertEqual(2, cko.elements_added)
        self.assertTrue(cko.remove(key_2))
        self.assertTrue(cko.check(key_1))

    def test_counting_same_fingerprint_separate_counts(self):
        """keys sharing a fingerprint should not share counts"""
        cko = CountingCuckooFilter.init_error_rate(0.001)
        key_1, key_2 = same_fingerprint_pair(cko)
        for _ in range(3):
            cko.add(key_1)
        self.assertEqual(0, cko.check(key_2))
        self.assertEqual(3, cko.check(key_1))

    def test_false_positive_rate(self):
        """the measured false positive rate should be below error_rate (was 0.46 here)"""
        cko = CuckooFilter.init_error_rate(0.001)
        for key in random_keys(1, 5000):
            cko.add(key)
        queries = random_keys(2, 50000, "q")
        rate = sum(cko.check(key) for key in queries) / len(queries)
        self.assertLess(rate, cko.error_rate)

    def test_false_positive_rate_after_expanding(self):
        """error_rate should bound the false positive rate after several expansions"""
        cko = CuckooFilter.init_error_rate(0.001, capacity=1000)
        for key in random_keys(3, 12000):
            cko.add(key)
        self.assertGreaterEqual(cko.layers, 3)
        queries = random_keys(4, 200000, "q")  # enough that counting noise stays well below the margin
        rate = sum(cko.check(key) for key in queries) / len(queries)
        self.assertLess(rate, cko.error_rate)

    def test_remove_keeps_other_keys(self):
        """removing keys should not remove other keys that were added (5.6% were lost)"""
        keys = random_keys(0, 2000)
        cko = CuckooFilter.init_error_rate(0.001)
        for key in keys:
            cko.add(key)
        # two different keys share an entry only if they share a fingerprint and a bucket pair,
        # about as often as a false positive
        self.assertGreaterEqual(cko.elements_added, 1998)
        for key in keys[:1000]:
            cko.remove(key)
        self.assertEqual(0, sum(not cko.check(key) for key in keys[1000:]))


class TestCuckooLen(unittest.TestCase):
    def test_len(self):
        """len() is the number of elements added, and an empty filter is falsy, like the quotient filters"""
        for cls in (CuckooFilter, CountingCuckooFilter):
            cko = cls(capacity=100)
            self.assertEqual(len(cko), 0)
            self.assertFalse(cko)
            cko.add("a")
            cko.add("b")
            cko.add("a")
            self.assertTrue(cko)
            self.assertEqual(len(cko), cko.elements_added)
        self.assertEqual(len(cko), 3)  # the counting filter counts repeats


class TestCuckooLoadFactor(unittest.TestCase):
    def test_load_factor_is_a_property(self):
        """load_factor is a property, as on the quotient filters (it was a method)"""
        cko = CuckooFilter(capacity=10, bucket_size=4)
        cko.add("a")
        self.assertEqual(cko.load_factor, 1 / 40)


class TestCuckooHashContract(unittest.TestCase):
    def test_hash_called_with_seed(self):
        """the cuckoo filters call hf(key, 0) like the quotient filters and HyperLogLog (they called hf(key))"""
        from probables import HyperLogLog, QuotientFilter

        def two_args(key, seed):
            return fnv_1a(key, seed)

        for cls in (CuckooFilter, CountingCuckooFilter):
            cko = cls(capacity=100, hash_function=two_args)
            cko.add("test")
            self.assertTrue(cko.check("test"))
        qf = QuotientFilter(quotient=8, hash_function=two_args)
        qf.add("test")
        self.assertTrue(qf.check("test"))
        hll = HyperLogLog(hash_function=two_args)
        hll.add("test")
        self.assertEqual(1, len(hll))


class TestCuckooLayer(unittest.TestCase):
    """Tests for a single table"""

    def test_alternate_is_involution(self):
        """either bucket and the fingerprint give the other bucket"""
        layer = CuckooLayer(capacity=1003, bucket_size=4, fingerprint_bits=14)
        rng = random.Random(5)
        for _ in range(1000):
            fingerprint, idx_1, idx_2 = layer.locate(rng.getrandbits(64))
            self.assertTrue(1 <= fingerprint < 2**14)
            self.assertEqual(idx_2, layer.alternate(idx_1, fingerprint))
            self.assertEqual(idx_1, layer.alternate(idx_2, fingerprint))

    def test_fingerprint_never_empty(self):
        """a mixed hash with zero low bits should not produce the empty marker"""
        layer = CuckooLayer(capacity=10, bucket_size=4, fingerprint_bits=8)
        for mixed in (0, 0xABCD00, 0xFFFFFFFF00000000, 255):
            fingerprint, _, _ = layer.locate(mixed)
            self.assertTrue(1 <= fingerprint <= 255)

    def test_fingerprints_are_uniform(self):
        """every non-empty fingerprint should be equally likely (0 was remapped to 1, doubling it)"""
        layer = CuckooLayer(capacity=10, bucket_size=4, fingerprint_bits=3)
        rng = random.Random(7)
        counts = Counter(layer.locate(rng.getrandbits(64))[0] for _ in range(70000))
        self.assertEqual(set(range(1, 8)), set(counts))
        for fingerprint in range(1, 8):
            self.assertAlmostEqual(10000, counts[fingerprint], delta=500)

    def test_false_positive_rate_short_fingerprints(self):
        """error_rate should hold for short fingerprints too (0.53 measured for error_rate 0.5)"""
        cko = CuckooFilter.init_error_rate(0.5, capacity=100, bucket_size=1)
        for key in random_keys(5, 3000):
            cko.add(key)
        self.assertGreaterEqual(cko.layers, 3)
        queries = random_keys(6, 50000, "q")
        rate = sum(cko.check(key) for key in queries) / len(queries)
        self.assertLess(rate, cko.error_rate)

    def test_storage_width(self):
        """fingerprints use 1, 2, or 4 bytes per slot"""
        for bits, size in ((8, 1), (9, 2), (16, 2), (17, 4), (32, 4)):
            layer = CuckooLayer(capacity=10, bucket_size=4, fingerprint_bits=bits)
            self.assertEqual(size, layer.slots.itemsize)
            self.assertEqual(40 * size, len(layer.to_bytes()))

    def test_failed_insert_leaves_layer_unchanged(self):
        """a failed insert undoes its kicks"""
        self.addCleanup(random.setstate, random.getstate())
        random.seed(0)
        layer = CuckooLayer(capacity=2, bucket_size=1, fingerprint_bits=16, counting=True)
        self.assertTrue(layer.insert(5, 0, 1, max_swaps=10, count=3))
        self.assertTrue(layer.insert(6, 0, 1, max_swaps=10, count=4))
        before = (bytes(layer.slots), bytes(layer.counts))
        self.assertFalse(layer.insert(7, 0, 1, max_swaps=10))
        self.assertEqual(before, (bytes(layer.slots), bytes(layer.counts)))

    def test_little_endian_bytes(self):
        """exported slots are little-endian on every platform"""
        layer = CuckooLayer(capacity=1, bucket_size=2, fingerprint_bits=16)
        layer.place(0x0102, 0, 0)
        self.assertEqual(b"\x02\x01\x00\x00", layer.to_bytes())

    def test_invalid_layer(self):
        """invalid parameters raise"""
        self.assertRaises(ValueError, CuckooLayer, 0, 4, 8)
        self.assertRaises(ValueError, CuckooLayer, 10, 0, 8)
        self.assertRaises(ValueError, CuckooLayer, 10, 4, 33)


class TestCuckooLayers(unittest.TestCase):
    """Tests for expanding by adding tables"""

    def test_expand_capacity_and_bits(self):
        """each table grows the capacity by expansion_rate and the fingerprint by one bit"""
        cko = CuckooFilter.init_error_rate(0.001, capacity=100, expansion_rate=3)
        self.assertEqual(14, cko.fingerprint_size_bits)
        cko.expand()
        cko.expand()
        self.assertEqual(3, cko.layers)
        self.assertEqual(900, cko.capacity)
        self.assertEqual([100, 200, 600], [layer.capacity for layer in cko._layers])
        self.assertEqual([14, 15, 16], [layer.fingerprint_bits for layer in cko._layers])
        self.assertEqual(14, cko.fingerprint_size_bits)

    def test_fingerprint_bits_stop_at_32(self):
        """fingerprints do not grow past 32 bits"""
        cko = CuckooFilter(capacity=10)
        cko.expand()
        self.assertEqual([32, 32], [layer.fingerprint_bits for layer in cko._layers])

    def test_expand_keeps_elements(self):
        """elements stay where they are and new elements go to the new table"""
        cko = CuckooFilter(capacity=100)
        keys = [str(i) for i in range(200)]
        for key in keys[:100]:
            cko.add(key)
        cko.expand()
        for key in keys[100:]:
            cko.add(key)
        self.assertEqual(200, cko.elements_added)
        for key in keys:
            self.assertTrue(cko.check(key))

    def test_removed_space_reused(self):
        """space freed in an older table is used before kicking in the newest"""
        cko = CuckooFilter(capacity=100)
        keys = [str(i) for i in range(50)]
        for key in keys:
            cko.add(key)
        cko.expand()
        cko.remove(keys[0])
        cko.add(keys[0])
        self.assertEqual(50, cko._layers[0].occupied())
        self.assertEqual(0, cko._layers[1].occupied())

    def test_full_without_expanding(self):
        """a full filter without auto_expand raises and keeps its elements"""
        cko = CuckooFilter(capacity=10, bucket_size=2, max_swaps=10, auto_expand=False)
        added = []
        with self.assertRaises(CuckooFilterFullError):
            for i in range(100):
                cko.add(str(i))
                added.append(str(i))
        self.assertEqual(1, cko.layers)
        self.assertEqual(len(added), cko.elements_added)
        for key in added:
            self.assertTrue(cko.check(key))

    def test_expansion_rate_validation(self):
        """expansion rate must be a whole number between 2 and 16"""
        for rate in (1, 1.5, 0, True, float("inf"), float("nan"), "2", 17):
            self.assertRaises(InitializationError, CuckooFilter, expansion_rate=rate)
        self.assertEqual(3, CuckooFilter(expansion_rate=3.0).expansion_rate)
        self.assertEqual(16, CuckooFilter(expansion_rate=16).expansion_rate)
        cko = CuckooFilter()
        with self.assertRaises(ValueError):
            cko.expansion_rate = 0
        cko.expansion_rate = 4.0
        self.assertEqual(4, cko.expansion_rate)
        self.assertIsInstance(cko.expansion_rate, int)

    def test_fingerprint_size_on_non_empty(self):
        """the fingerprint size can only change on an empty filter"""
        cko = CuckooFilter()
        cko.fingerprint_size = 2
        self.assertEqual(16, cko.fingerprint_size_bits)
        self.assertEqual(16 / (2**16 - 1), cko.error_rate)
        cko.add("test")
        with self.assertRaises(ValueError):
            cko.fingerprint_size = 3

    def test_error_rate_validation(self):
        """error rates outside (0, 1) or needing more than 32 bits raise"""
        for error_rate in (0, 1, -0.1, 1e-10):
            self.assertRaises(InitializationError, CuckooFilter.init_error_rate, error_rate)
        self.assertEqual(32, CuckooFilter.init_error_rate(4e-9).fingerprint_size_bits)

    def test_buckets_is_a_copy(self):
        """changing buckets does not change the filter"""
        cko = CuckooFilter(capacity=10)
        cko.add("test")
        buckets = cko.buckets
        self.assertEqual(1, sum(len(bucket) for bucket in buckets))
        for bucket in buckets:
            bucket.clear()
        self.assertTrue(cko.check("test"))


class TestCuckooExport(unittest.TestCase):
    """Tests for the export format"""

    def _round_trip(self, cls):
        cko = cls.init_error_rate(0.001, capacity=50, max_swaps=100)
        keys = [f"key-{i}" for i in range(1000)]
        for key in keys:
            cko.add(key)
        cko.add(keys[7])
        self.assertGreater(cko.layers, 1)
        data = bytes(cko)

        cko2 = cls.frombytes(data, error_rate=0.001)
        self.assertEqual(data, bytes(cko2))
        self.assertEqual(cko.layers, cko2.layers)
        self.assertEqual(cko.capacity, cko2.capacity)
        self.assertEqual(cko.elements_added, cko2.elements_added)
        self.assertEqual(cko.load_factor, cko2.load_factor)
        for key in keys:
            self.assertTrue(cko2.check(key))
        cko2.add("one more")
        self.assertTrue(cko2.check("one more"))
        return cko2

    def test_round_trip(self):
        """an expanded filter keeps every element through export and load"""
        self._round_trip(CuckooFilter)

    def test_counting_round_trip(self):
        """an expanded counting filter keeps every element and count through export and load"""
        cko = self._round_trip(CountingCuckooFilter)
        self.assertEqual(2, cko.check("key-7"))
        # 1001 different keys; a few may share an entry with a key of the same fingerprint and buckets
        self.assertEqual(sum(len(bucket) for bucket in cko.buckets), cko.unique_elements)
        self.assertGreater(cko.unique_elements, 990)

    def test_load_file(self):
        """load_error_rate checks the stored error rate"""
        cko = CuckooFilter.init_error_rate(0.001)
        cko.add("test")
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
            cko.export(fobj.name)
            ckf = CuckooFilter.load_error_rate(0.001, fobj.name)
            self.assertTrue(ckf.check("test"))
            self.assertRaises(InitializationError, CuckooFilter.load_error_rate, 0.01, fobj.name)

    def test_zero_fingerprint_round_trip(self):
        """a key whose fingerprint bits are all 0 survives export and load (it was dropped)"""
        key = "z179"  # fnv_1a(key) ends in 8 zero bits
        self.assertEqual(0, fnv_1a(key) & 0xFF)
        for cls in (CuckooFilter, CountingCuckooFilter):
            cko = cls(capacity=100, finger_size=1)
            cko.add(key)
            cko2 = cls.frombytes(bytes(cko))
            self.assertTrue(cko2.check(key))
            self.assertEqual(1, cko2.elements_added)

    def test_compact_export(self):
        """14 bit fingerprints take 2 bytes per slot"""
        cko = CuckooFilter.init_error_rate(0.001)
        header = CuckooFilter._HEADER.size + CuckooFilter._LAYER_HEADER.size
        self.assertEqual(header + 10000 * 4 * 2, len(bytes(cko)))

    def test_invalid_data(self):
        """data that is not a valid export raises InitializationError"""
        cko = CuckooFilter(capacity=10)
        cko.add("test")
        data = bytes(cko)
        old_format = bytes(10 * 4 * 4) + bytes(8)  # buckets then (bucket_size, max_swaps)
        bad_version = data[:4] + b"\x09" + data[5:]
        bad_capacity = data[: CuckooFilter._HEADER.size] + b"\xff" * 8 + data[CuckooFilter._HEADER.size + 8 :]
        for bad in (b"", old_format, bad_version, data[:-1], data + b"\x00", bad_capacity):
            self.assertRaises(InitializationError, CuckooFilter.frombytes, bad)
        self.assertRaises(InitializationError, CountingCuckooFilter.frombytes, data)
        self.assertRaises(InitializationError, CuckooFilter.frombytes, bytes(CountingCuckooFilter(capacity=10)))
        self.assertRaises(InitializationError, CuckooFilter.frombytes, data, error_rate=0.5)

    def test_max_swaps_limit(self):
        """max_swaps above the limit raises, from the constructor and from an export"""
        self.assertRaises(InitializationError, CuckooFilter, max_swaps=100_001)
        self.assertEqual(100_000, CuckooFilter(capacity=10, max_swaps=100_000).max_swaps)
        header = list(CuckooFilter._HEADER.unpack_from(bytes(CuckooFilter(capacity=10))))
        header[5] = 0xFFFFFFFF  # max_swaps
        data = CuckooFilter._HEADER.pack(*header) + bytes(CuckooFilter(capacity=10))[CuckooFilter._HEADER.size :]
        self.assertRaises(InitializationError, CuckooFilter.frombytes, data)

    def test_export_keeps_expansion_settings(self):
        """auto_expand and expansion_rate survive export and import (a reloaded filter always expanded by 2)"""
        for cls in (CuckooFilter, CountingCuckooFilter):
            cko = cls.init_error_rate(0.001, capacity=10, auto_expand=False, expansion_rate=4)
            cko.add("test")
            loaded = cls.frombytes(bytes(cko))
            self.assertFalse(loaded.auto_expand)
            self.assertEqual(4, loaded.expansion_rate)
            with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
                cko.export(fobj.name)
                for loaded in (cls(filepath=fobj.name), cls.load_error_rate(0.001, fobj.name)):
                    self.assertFalse(loaded.auto_expand)
                    self.assertEqual(4, loaded.expansion_rate)

    def test_invalid_expansion_settings_in_export(self):
        """an export with an invalid auto_expand or expansion_rate raises"""
        data = bytes(CuckooFilter(capacity=10))
        for index, value in ((3, 2), (6, 1), (6, 0), (6, 17), (6, 0xFFFFFFFF)):  # auto_expand, expansion_rate
            header = list(CuckooFilter._HEADER.unpack_from(data))
            header[index] = value
            bad = CuckooFilter._HEADER.pack(*header) + data[CuckooFilter._HEADER.size :]
            self.assertRaises(InitializationError, CuckooFilter.frombytes, bad)

    def test_layers_must_follow_expansion(self):
        """a crafted export with tables that expansion cannot produce raises (1,000,000 tiny tables loaded)"""
        base = CuckooFilter(capacity=1, bucket_size=1, finger_size=4)
        header = list(CuckooFilter._HEADER.unpack_from(bytes(base)))
        header[8] = 1000  # number of tables, each 1 bucket of one 32 bit slot
        tiny = CuckooFilter._LAYER_HEADER.pack(1, 32) + bytes(4)
        self.assertRaises(InitializationError, CuckooFilter.frombytes, CuckooFilter._HEADER.pack(*header) + tiny * 1000)

        grown = CuckooFilter(capacity=10, bucket_size=1, finger_size=1)  # first table: 10 x 8 bit slots
        grown.expand()
        data = bytes(grown)
        first = data[: CuckooFilter._HEADER.size + CuckooFilter._LAYER_HEADER.size + 10]
        self.assertEqual(data, first + CuckooFilter._LAYER_HEADER.pack(10, 9) + bytes(10 * 2))  # what expand wrote
        for capacity, bits in ((10, 8), (10, 10), (5, 9), (15, 9), (160, 9)):  # fingerprint bits or capacity off
            slot_bytes = 1 if bits <= 8 else 2
            crafted = first + CuckooFilter._LAYER_HEADER.pack(capacity, bits) + bytes(capacity * slot_bytes)
            with self.subTest(capacity=capacity, bits=bits):
                self.assertRaises(InitializationError, CuckooFilter.frombytes, crafted)
        for capacity in (20, 150):  # expansion rates 3 and 16 are valid
            crafted = first + CuckooFilter._LAYER_HEADER.pack(capacity, 9) + bytes(capacity * 2)
            self.assertEqual(10 + capacity, CuckooFilter.frombytes(crafted).capacity)

    def test_layers_with_changed_expansion_rate_load(self):
        """tables added after changing expansion_rate still load"""
        cko = CuckooFilter(capacity=10)
        cko.expand()  # +10
        cko.expansion_rate = 4
        cko.expand()  # +60
        cko.expansion_rate = 16
        cko.expand()  # +1200
        cko.add("test")
        loaded = CuckooFilter.frombytes(bytes(cko))
        self.assertEqual(cko.capacity, loaded.capacity)
        self.assertEqual(4, loaded.layers)
        self.assertTrue(loaded.check("test"))

    def test_bucket_size_limit(self):
        """bucket_size above the limit raises, from the constructor and from an otherwise valid export"""
        self.assertRaises(InitializationError, CuckooFilter, bucket_size=1025)
        self.assertEqual(1024, CuckooFilter(capacity=2, bucket_size=1024).bucket_size)
        data = bytes(CuckooFilter(capacity=2, bucket_size=1024, finger_size=1))
        header = list(CuckooFilter._HEADER.unpack_from(data))
        header[4] = 2048  # bucket_size: one table of 1 bucket x 2048 slots has the same size as 2 x 1024
        layer_header = CuckooFilter._LAYER_HEADER.pack(1, 8)
        tables = data[CuckooFilter._HEADER.size + CuckooFilter._LAYER_HEADER.size :]
        self.assertRaises(
            InitializationError, CuckooFilter.frombytes, CuckooFilter._HEADER.pack(*header) + layer_header + tables
        )

    def test_fingerprint_too_wide(self):
        """a stored fingerprint wider than its table raises"""
        layer = CuckooLayer(capacity=1, bucket_size=1, fingerprint_bits=9)
        self.assertRaises(ValueError, layer.load_bytes, (0x3FF).to_bytes(2, "little"))
        cko = CuckooFilter(capacity=1, bucket_size=1, finger_size=2)
        data = bytearray(bytes(cko))
        data[CuckooFilter._HEADER.size + 8] = 9  # first table: 9 bit fingerprints, 2 byte slots
        data[-2:] = (0x3FF).to_bytes(2, "little")
        self.assertRaises(InitializationError, CuckooFilter.frombytes, bytes(data))


class TestCuckooReviewFixes(unittest.TestCase):
    """Tests for issues found in code review"""

    def test_load_bad_file_raises_initialization_error(self):
        """a truncated or padded file raises InitializationError, not BufferError"""
        cko = CuckooFilter(capacity=10)
        cko.add("test")
        data = bytes(cko)
        for bad in (data[:-3], data + b"\x00"):
            with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
                Path(fobj.name).write_bytes(bad)
                self.assertRaises(InitializationError, CuckooFilter, filepath=fobj.name)
                self.assertRaises(InitializationError, CuckooFilter.load_error_rate, cko.error_rate, fobj.name)

    def test_large_buckets_round_trip(self):
        """a filter whose error bound reaches 1 can be exported and loaded"""
        cko = CuckooFilter(capacity=10, bucket_size=64, finger_size=1)
        self.assertEqual(1.0, cko.error_rate)
        cko.add("test")
        cko2 = CuckooFilter.frombytes(bytes(cko))
        self.assertTrue(cko2.check("test"))
        self.assertEqual(1.0, cko2.error_rate)

    def test_32_bit_hash(self):
        """a 32 bit hash with 32 bit fingerprints still spreads keys over every bucket"""
        cko = CuckooFilter(capacity=1000, hash_function=fnv_1a_32)
        keys = [str(i) for i in range(3000)]
        for key in keys:
            cko.add(key)
        self.assertEqual(1, cko.layers)  # 75% full without expanding
        for key in keys:
            self.assertTrue(cko.check(key))
        first_buckets = {locate(cko, key)[1] for key in keys}
        self.assertGreater(len(first_buckets), 900)

    def test_error_rate_includes_32_bit_tables(self):
        """tables past 32 bits add to error_rate"""
        cko = CuckooFilter(capacity=10)
        initial = cko.error_rate
        self.assertEqual(16 / (2**32 - 1), initial)
        for _ in range(3):
            cko.expand()
        self.assertEqual(4 * 8 / (2**32 - 1), cko.error_rate)  # four 32 bit tables at 2b / (2^32 - 1) each
        self.assertEqual(initial, CuckooFilter.frombytes(bytes(cko))._error_rate)

    def test_counting_bin_has_no_mutators(self):
        """bins are read-only copies, so increment() and decrement() were removed"""
        cko = CountingCuckooFilter(capacity=10)
        cko.add("a")
        (entry,) = next(bucket for bucket in cko.buckets if bucket)
        self.assertEqual(1, entry.count)
        self.assertFalse(hasattr(entry, "increment"))
        self.assertFalse(hasattr(entry, "decrement"))

    def test_buckets_view(self):
        """buckets is a sequence over every table, built per access"""
        cko = CuckooFilter(capacity=10, bucket_size=2)
        cko.expand()
        cko.add("a")
        buckets = cko.buckets
        self.assertEqual(20, len(buckets))
        self.assertEqual(buckets[-1], buckets[19])
        self.assertEqual(buckets[15:17], [buckets[15], buckets[16]])
        self.assertEqual(1, sum(len(bucket) for bucket in buckets))
        self.assertRaises(IndexError, buckets.__getitem__, 20)
        self.assertRaises(IndexError, buckets.__getitem__, -21)
        (fingerprint,) = next(bucket for bucket in buckets if bucket)
        self.assertEqual(locate(cko, "a")[0], fingerprint)

    def test_init_error_rate_allocates_once(self):
        """init_error_rate and frombytes build only the tables they keep"""
        created = []
        original = CuckooLayer.__init__

        def tracking_init(layer, *args, **kwargs):
            created.append(args)
            original(layer, *args, **kwargs)

        CuckooLayer.__init__ = tracking_init  # type: ignore
        try:
            cko = CuckooFilter.init_error_rate(0.001, capacity=100)
            self.assertEqual(1, len(created))
            created.clear()
            CuckooFilter.frombytes(bytes(cko))
            self.assertEqual(1, len(created))
        finally:
            CuckooLayer.__init__ = original  # type: ignore


if __name__ == "__main__":
    unittest.main()
