#!/usr/bin/env python
"""Tests for the cuckoo filters' per-filter seed; unlike the other cuckoo tests, the seed is random here"""

import sys
import unittest
from pathlib import Path

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))

from probables import CountingCuckooFilter, CuckooFilter  # noqa: E402
from probables.cuckoo._layer import CuckooLayer, fingerprint_hash, index_hash  # noqa: E402
from probables.hashes import fnv_1a  # noqa: E402


def keys_for_buckets(capacity: int, buckets: int, count: int) -> list[str]:
    """keys whose two buckets both fall in the first `buckets` buckets of a table without a seed

    Anyone can compute these, since the default hash has no secret"""
    layer = CuckooLayer(capacity, bucket_size=4, fingerprint_bits=32)
    keys = []
    i = 0
    while len(keys) < count:
        key = f"chosen-{i}"
        hash_val = fnv_1a(key)
        _, idx_1, idx_2 = layer.locate(index_hash(hash_val))
        if idx_1 < buckets and idx_2 < buckets:
            keys.append(key)
        i += 1
    return keys


def keys_for_paired_buckets(capacity: int, count: int) -> list[str]:
    """keys whose fingerprint, if it were the low 32 bits of the public hash, has `H(fp) % capacity == 0`

    Every such key's buckets would be a pair `{i, -i}`, so the table would fill like 2-bucket bins"""
    keys = []
    i = 0
    while len(keys) < count:
        key = f"paired-{i}"
        if fingerprint_hash((fnv_1a(key) & 0xFFFFFFFF) or 1) % capacity == 0:
            keys.append(key)
        i += 1
    return keys


class TestCuckooSeed(unittest.TestCase):
    """Each filter picks a random seed that changes the fingerprints and buckets of keys"""

    def test_chosen_keys_do_not_force_expansion(self):
        """keys chosen to overload 5 of 100 buckets forced an expansion at 5% load without a seed"""
        keys = keys_for_buckets(capacity=100, buckets=5, count=21)  # 21 keys for 5 x 4 slots
        for cls in (CuckooFilter, CountingCuckooFilter):
            cko = cls(capacity=100, bucket_size=4)
            for key in keys:
                cko.add(key)
            self.assertEqual(1, cko.layers)
            self.assertTrue(all(cko.check(key) for key in keys))

    def test_chosen_fingerprints_do_not_force_expansion(self):
        """keys chosen by their fingerprint forced an expansion at 23% to 37% load when only the bucket was seeded"""
        keys = keys_for_paired_buckets(capacity=100, count=300)  # 75% of 400 slots
        cko = CuckooFilter(capacity=100, bucket_size=4)
        for key in keys:
            cko.add(key)
        self.assertEqual(1, cko.layers)

    def test_filters_have_different_seeds(self):
        """two filters get different seeds, so the same keys give different exports"""
        filters = [CuckooFilter(capacity=100) for _ in range(2)]
        for cko in filters:
            for i in range(50):
                cko.add(str(i))
        self.assertNotEqual(filters[0]._seed, filters[1]._seed)
        self.assertNotEqual(bytes(filters[0]), bytes(filters[1]))

    def test_round_trip_keeps_seed(self):
        """a loaded filter has the seed it was exported with, so every key is still found"""
        for cls in (CuckooFilter, CountingCuckooFilter):
            cko = cls.init_error_rate(0.001, capacity=50)
            keys = [f"key-{i}" for i in range(500)]
            for key in keys:
                cko.add(key)
            self.assertGreater(cko.layers, 1)
            loaded = cls.frombytes(bytes(cko), error_rate=0.001)
            self.assertEqual(cko._seed, loaded._seed)
            self.assertEqual(bytes(cko), bytes(loaded))
            self.assertTrue(all(loaded.check(key) for key in keys))
            loaded.add("one more")
            self.assertTrue(loaded.check("one more"))


if __name__ == "__main__":
    unittest.main()
