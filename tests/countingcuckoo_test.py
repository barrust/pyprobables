#!/usr/bin/env python3
"""Unittest class"""

import hashlib
import os
import random
import sys
import unittest
from pathlib import Path

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))

from probables import CountingCuckooFilter, CuckooFilterFullError  # noqa: E402
from probables.hashes import fnv_1a  # noqa: E402
from tests.utilities import NamedTemporaryFile, calc_file_md5, fixed_cuckoo_seed  # noqa: E402

DELETE_TEMP_FILES = True

# these tests depend on where keys land, so they use seed 0 (the layout without a seed); see cuckoo_seed_test.py
_FIXED_SEED = fixed_cuckoo_seed()


def setUpModule():
    _FIXED_SEED.start()


def tearDownModule():
    _FIXED_SEED.stop()


class TestCountingCuckooFilter(unittest.TestCase):
    """base Cuckoo Filter test"""

    def test_c_cuckoo_filter_default(self):
        """test counting cuckoo filter default properties"""
        cko = CountingCuckooFilter()
        self.assertEqual(10000, cko.capacity)
        self.assertEqual(4, cko.bucket_size)
        self.assertEqual(500, cko.max_swaps)
        self.assertEqual(2, cko.expansion_rate)
        self.assertEqual(True, cko.auto_expand)

    def test_c_cuckoo_filter_diff(self):
        """test counting cuckoo filter non-standard properties"""
        cko = CountingCuckooFilter(
            capacity=100,
            bucket_size=2,
            max_swaps=5,
            expansion_rate=4,
            auto_expand=False,
        )
        self.assertEqual(100, cko.capacity)
        self.assertEqual(2, cko.bucket_size)
        self.assertEqual(5, cko.max_swaps)
        self.assertEqual(4, cko.expansion_rate)
        self.assertEqual(False, cko.auto_expand)

    def test_c_cuckoo_filter_add(self):
        """test adding to the counting cuckoo filter"""
        cko = CountingCuckooFilter()
        cko.add("this is a test")
        self.assertEqual(cko.elements_added, 1)
        cko.add("this is another test")
        self.assertEqual(cko.elements_added, 2)
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)

    def test_c_cuckoo_filter_remove(self):
        """test removing from the counting cuckoo filter"""
        cko = CountingCuckooFilter()
        cko.add("this is a test")
        self.assertEqual(cko.elements_added, 1)
        cko.add("this is another test")
        self.assertEqual(cko.elements_added, 2)
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)
        self.assertEqual(cko.unique_elements, 3)
        cko.add("this is a test")
        cko.add("this is a test")
        cko.add("this is a test")
        self.assertEqual(cko.elements_added, 6)
        self.assertEqual(cko.unique_elements, 3)

        res = cko.remove("this is another test")
        self.assertEqual(res, 0)  # the count after removing its only copy
        self.assertEqual(cko.elements_added, 5)
        self.assertEqual(cko.unique_elements, 2)

        self.assertTrue(cko.check("this is a test"))
        self.assertFalse(cko.check("this is another test"))
        self.assertTrue(cko.check("this is yet another test"))

    def test_c_cuckoo_filter_add_remove_return_counts(self):
        """add and remove return the count, like the other counting structures (remove returned a bool)"""
        cko = CountingCuckooFilter()
        self.assertEqual([cko.add("a") for _ in range(2)], [1, 2])
        self.assertEqual([cko.remove("a") for _ in range(3)], [1, 0, 0])
        self.assertEqual(cko.remove("never added"), 0)

    def test_c_cuckoo_filter_rmv_miss(self):
        """test removing from the counting cuckoo filter when not present"""
        cko = CountingCuckooFilter()
        cko.add("this is a test")
        self.assertEqual(cko.elements_added, 1)
        cko.add("this is another test")
        self.assertEqual(cko.elements_added, 2)
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)

        res = cko.remove("this is still a test")
        self.assertFalse(res)
        self.assertEqual(cko.elements_added, 3)
        self.assertTrue(cko.check("this is a test"))
        self.assertTrue(cko.check("this is another test"))
        self.assertTrue(cko.check("this is yet another test"))

    def test_c_cuckoo_filter_lots(self):
        """test inserting lots into the counting cuckoo filter"""
        cko = CountingCuckooFilter(capacity=100, bucket_size=2, max_swaps=100)
        for i in range(125):
            cko.add(str(i))
        self.assertEqual(cko.elements_added, 125)

    def test_c_cuckoo_filter_full(self):
        """test inserting until counting cuckoo filter is full"""

        def runner():
            """runner"""
            cko = CountingCuckooFilter(capacity=100, bucket_size=2, max_swaps=100, auto_expand=False)
            for i in range(250):  # more keys than the 200 slots
                cko.add(str(i))

        self.assertRaises(CuckooFilterFullError, runner)

    def test_c_cuckoo_full_msg(self):
        """test exception message for full counting cuckoo filter"""
        try:
            cko = CountingCuckooFilter(capacity=100, bucket_size=2, max_swaps=100, auto_expand=False)
            for i in range(250):  # more keys than the 200 slots
                cko.add(str(i))
        except CuckooFilterFullError as ex:
            msg = "The CountingCuckooFilter is currently full"
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_c_cuckoo_filter_full_preserves_elements(self):
        """test that a failed insertion does not remove previously added elements"""
        self.addCleanup(random.setstate, random.getstate())
        random.seed(0)
        cko = CountingCuckooFilter(capacity=4, bucket_size=1, max_swaps=1, auto_expand=False)
        added = []
        with self.assertRaises(CuckooFilterFullError):
            for i in range(10):  # more keys than the 4 slots
                cko.add(f"k{i}")
                added.append(f"k{i}")
        self.assertEqual(len(added), cko.elements_added)
        for key in added:
            self.assertTrue(cko.check(key))

    def test_c_cuckoo_filter_expand_keeps_elements(self):
        """test that expanding a full filter keeps every element and count"""
        self.addCleanup(random.setstate, random.getstate())
        random.seed(0)
        cko = CountingCuckooFilter(capacity=4, bucket_size=1, max_swaps=1)
        added = [f"k{i}" for i in range(40)]
        for key in added:
            cko.add(key)
            cko.add(key)
        self.assertGreater(cko.layers, 1)
        self.assertEqual(80, cko.elements_added)
        self.assertEqual(40, cko.unique_elements)
        for key in added:
            self.assertEqual(2, cko.check(key))

    def test_c_cuckoo_idx(self):
        """test that the indexing works correctly for counting cuckoo filter
        swap"""
        cko = CountingCuckooFilter(capacity=100, bucket_size=2, max_swaps=5)
        txt = "this is a test"
        hash_val = cko._key_hash(txt)
        fingerprint, idx_1, idx_2 = cko._layers[0].locate(cko._index_hash(hash_val))
        self.assertEqual(idx_2, cko._layers[0].alternate(idx_1, fingerprint))
        self.assertEqual(idx_1, cko._layers[0].alternate(idx_2, fingerprint))

    def test_c_cuckoo_filter_check(self):
        """test checking if element in counting cuckoo filter"""
        cko = CountingCuckooFilter()
        cko.add("this is a test")
        cko.add("this is another test")
        cko.add("this is yet another test")
        self.assertEqual(cko.check("this is a test"), True)
        self.assertEqual(cko.check("this is another test"), True)
        self.assertEqual(cko.check("this is yet another test"), True)
        self.assertEqual(cko.check("this is not another test"), False)
        self.assertEqual(cko.check("this is not a test"), False)

    def test_c_cuckoo_filter_in(self):
        """test checking using 'in' counting cuckoo filter"""
        cko = CountingCuckooFilter()
        cko.add("this is a test")
        cko.add("this is another test")
        cko.add("this is yet another test")
        self.assertEqual("this is a test" in cko, True)
        self.assertEqual("this is another test" in cko, True)
        self.assertEqual("this is yet another test" in cko, True)
        self.assertEqual("this is not another test" in cko, False)
        self.assertEqual("this is not a test" in cko, False)

    def test_c_cuckoo_filter_dup_add(self):
        """test adding same item multiple times counting cuckoo filter"""
        cko = CountingCuckooFilter()
        cko.add("this is a test")
        cko.add("this is another test")
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)
        cko.add("this is a test")
        cko.add("this is another test")
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 6)
        self.assertEqual(cko.unique_elements, 3)

    def test_c_cuckoo_filter_l_fact(self):
        """test the load factor of the counting cuckoo filter"""
        cko = CountingCuckooFilter(capacity=100, bucket_size=2, max_swaps=10)
        self.assertEqual(cko.load_factor, 0.0)
        for i in range(50):
            cko.add(str(i))
        self.assertEqual(cko.load_factor, 0.25)
        for i in range(50):
            cko.add(str(i + 50))

        if cko.capacity == 200:  # self expanded
            self.assertEqual(cko.load_factor, 0.25)
        else:
            self.assertEqual(cko.load_factor, 0.50)

        for i in range(100):
            cko.add(str(i))
        if cko.capacity == 200:  # self expanded
            self.assertEqual(cko.load_factor, 0.25)
        else:
            self.assertEqual(cko.load_factor, 0.50)

    def test_c_cuckoo_filter_export(self):
        """test exporting a counting cuckoo filter"""
        md5sum = "7bb3c649a5c8a2878b687329d888ddfe"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cck", delete=DELETE_TEMP_FILES) as fobj:
            cko = CountingCuckooFilter(capacity=1000, bucket_size=2, auto_expand=False)
            for i in range(100):
                cko.add(str(i))

            cko.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5sum, md5_out)

    def test_c_cuckoo_filter_bytes(self):
        """test exporting a counting cuckoo filter"""
        md5sum = "7bb3c649a5c8a2878b687329d888ddfe"
        cko = CountingCuckooFilter(capacity=1000, bucket_size=2, auto_expand=False)
        for i in range(100):
            cko.add(str(i))
        md5_out = hashlib.md5(bytes(cko)).hexdigest()
        self.assertEqual(md5sum, md5_out)

    def test_c_cuckoo_filter_frombytes(self):
        """test initializing a counting cuckoo filter frombytes"""
        cko = CountingCuckooFilter(capacity=1000, bucket_size=2, auto_expand=False)
        for i in range(100):
            cko.add(str(i))
        bytes_out = bytes(cko)

        cko2 = CountingCuckooFilter.frombytes(bytes_out)

        self.assertEqual(bytes_out, bytes(cko2))
        for i in range(100):
            self.assertTrue(cko2.check(str(i)))
        self.assertFalse(cko2.check("999"))

    def test_c_cuckoo_filter_frombytes_error_rate(self):
        """test that the error rate matches the loaded bucket size"""
        cko = CountingCuckooFilter(capacity=100, bucket_size=8)
        cko2 = CountingCuckooFilter.frombytes(bytes(cko))
        self.assertEqual(cko.error_rate, cko2.error_rate)

    def test_c_cuckoo_filter_zero_fingerprint(self):
        """test that an element whose hash bits are all 0 is kept when exported and loaded"""
        self.assertEqual(fnv_1a("50") & 0xFF, 0)
        cko = CountingCuckooFilter(capacity=100, finger_size=1)
        cko.add("50")
        cko.add("50")
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cck", delete=DELETE_TEMP_FILES) as fobj:
            cko.export(fobj.name)
            ckf = CountingCuckooFilter(filepath=fobj.name, finger_size=1)
        self.assertEqual(ckf.check("50"), 2)
        self.assertEqual(ckf.elements_added, 2)
        self.assertTrue(ckf.remove("50"))
        self.assertEqual(ckf.elements_added, 1)

    def test_c_cuckoo_filter_load(self):
        """test loading a saved counting cuckoo filter"""
        md5sum = "7bb3c649a5c8a2878b687329d888ddfe"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cck", delete=DELETE_TEMP_FILES) as fobj:
            cko = CountingCuckooFilter(capacity=1000, bucket_size=2, auto_expand=False)
            for i in range(100):
                cko.add(str(i))

            cko.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5sum, md5_out)

            ckf = CountingCuckooFilter(filepath=fobj.name)
            for i in range(100):
                self.assertEqual(ckf.check(str(i)), 1)

            self.assertEqual(1000, ckf.capacity)
            self.assertEqual(2, ckf.bucket_size)
            self.assertEqual(500, ckf.max_swaps)
            self.assertEqual(0.05, ckf.load_factor)

    def test_c_cuckoo_filter_expand_els(self):
        """test out the expansion of the counting cuckoo filter"""
        cko = CountingCuckooFilter()
        for i in range(200):
            cko.add(str(i))
        cko.expand()
        for i in range(200):
            self.assertGreater(cko.check(str(i)), 0)
        self.assertEqual(20000, cko.capacity)

    def test_c_cuckoo_filter_expand_duplicates(self):
        """test that expanding preserves the count of duplicate keys"""
        cko = CountingCuckooFilter(capacity=10)
        for _ in range(3):
            cko.add("a")
        for i in range(20):
            cko.add(str(i))
        total = cko.elements_added
        cko.expand()
        self.assertEqual(total, cko.elements_added)
        self.assertEqual(3, cko.check("a"))
        for _ in range(3):
            cko.remove("a")
        self.assertEqual(total - 3, cko.elements_added)

    def test_c_cuckoo_filter_auto_exp(self):
        """test inserting until counting cuckoo filter is full"""
        cko = CountingCuckooFilter(capacity=100, bucket_size=2, max_swaps=100)
        for i in range(375):  # this would fail if it doesn't expand
            cko.add(str(i))
        self.assertGreater(cko.layers, 1)
        self.assertGreaterEqual(cko.capacity, 200)  # 375 keys need at least 188 buckets of 2
        self.assertEqual(375, cko.elements_added)
        for i in range(375):
            self.assertGreater(cko.check(str(i)), 0)

    def test_c_cuckoo_filter_bin(self):
        """test the cuckoo bin repr"""
        cko = CountingCuckooFilter(capacity=1, bucket_size=2, max_swaps=100)
        cko.add("this is a test")
        self.assertRegex(str(cko.buckets[0]), r"^\[\(fingerprint:\d+ count:1\)\]$")

    def test_c_cuckoo_filter_str(self):
        """test the str representation of the counting cuckoo filter"""
        cko = CountingCuckooFilter(capacity=100, bucket_size=2, max_swaps=100)
        for i in range(75):
            cko.add(str(i))
        msg = (
            "CountingCuckooFilter:\n"
            "\tCapacity: 100\n"
            "\tTotal Bins: 200\n"
            "\tLoad Factor: 37.5%\n"
            "\tInserted Elements: 75\n"
            "\tMax Swaps: 100\n"
            "\tExpansion Rate: 2\n"
            "\tAuto Expand: True"
        )
        self.assertEqual(str(cko), msg)


class TestCuckooFilterErrorRate(unittest.TestCase):
    """Test CountingCuckooFilter using Error Rate"""

    def test_c_cuckoo_filter_er_default(self):
        """test cuckoo filter default properties"""
        cko = CountingCuckooFilter.init_error_rate(0.00001)
        self.assertEqual(10000, cko.capacity)
        self.assertEqual(4, cko.bucket_size)
        self.assertEqual(500, cko.max_swaps)
        self.assertEqual(2, cko.expansion_rate)
        self.assertEqual(True, cko.auto_expand)
        self.assertEqual(3, cko.fingerprint_size)
        self.assertEqual(21, cko.fingerprint_size_bits)
        self.assertEqual(0.00001, cko.error_rate)

    def test_c_cuckoo_filter_er_add_check(self):
        """test adding to the cuckoo filter"""
        cko = CountingCuckooFilter.init_error_rate(0.00001)
        cko.add("this is a test")
        self.assertEqual(cko.elements_added, 1)
        cko.add("this is another test")
        self.assertEqual(cko.elements_added, 2)
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)

        # check
        self.assertEqual(cko.check("this is a test"), True)
        self.assertEqual(cko.check("this is another test"), True)
        self.assertEqual(cko.check("this is yet another test"), True)
        self.assertEqual(cko.check("this is not another test"), False)
        self.assertEqual(cko.check("this is not a test"), False)

        # use of `in`
        self.assertEqual("this is a test" in cko, True)
        self.assertEqual("this is another test" in cko, True)
        self.assertEqual("this is yet another test" in cko, True)
        self.assertEqual("this is not another test" in cko, False)
        self.assertEqual("this is not a test" in cko, False)

    def test_c_cuckoo_filter_er_export(self):
        """test exporting a cuckoo filter"""
        md5sum = "13108276935ed0fe414d0836afb09c16"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
            cko = CountingCuckooFilter.init_error_rate(0.00001)
            for i in range(1000):
                cko.add(str(i))
            cko.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5sum, md5_out)

    def test_c_cuckoo_filter_load(self):
        """test loading a saved cuckoo filter"""
        md5sum = "3b975fc1042d167af751ca4d83e8155f"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
            cko = CountingCuckooFilter.init_error_rate(0.00001)
            for i in range(1000):
                cko.add(str(i))
                if i % 2 == 1:
                    cko.add(str(i))
            cko.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5sum, md5_out)

            ckf = CountingCuckooFilter.load_error_rate(error_rate=0.00001, filepath=fobj.name)
            for i in range(1000):
                self.assertEqual(ckf.check(str(i)), (i % 2) + 1)

            self.assertEqual(10000, ckf.capacity)
            self.assertEqual(4, ckf.bucket_size)
            self.assertEqual(500, ckf.max_swaps)
            self.assertEqual(2, ckf.expansion_rate)
            self.assertEqual(True, ckf.auto_expand)
            self.assertEqual(21, ckf.fingerprint_size_bits)
            self.assertEqual(3, ckf.fingerprint_size)
            self.assertEqual(0.00001, ckf.error_rate)
            self.assertEqual(0.025, ckf.load_factor)

    def test_c_cuckoo_filter_er_bytes(self):
        """test exporting a cuckoo filter to bytes"""
        md5sum = "13108276935ed0fe414d0836afb09c16"
        cko = CountingCuckooFilter.init_error_rate(0.00001)
        for i in range(1000):
            cko.add(str(i))
        md5_out = hashlib.md5(bytes(cko)).hexdigest()
        self.assertEqual(md5sum, md5_out)

    def test_c_cuckoo_filter_er_frombytes(self):
        """test initializing a couting cuckoo filter from bytes"""
        cko = CountingCuckooFilter.init_error_rate(0.00001, capacity=3000)
        for i in range(1000):
            cko.add(str(i))
        bytes_out = bytes(cko)

        cko2 = CountingCuckooFilter.frombytes(bytes_out, error_rate=0.00001)

        self.assertEqual(bytes_out, bytes(cko2))
        for i in range(1000):
            self.assertTrue(cko2.check(str(i)))
        self.assertFalse(cko2.check("9999"))
        self.assertEqual(cko2.capacity, 3000)

    def test_c_cuckoo_filter_er_remove(self):
        """test removing from the counting cuckoo filter"""
        cko = CountingCuckooFilter.init_error_rate(0.00001)
        cko.add("this is a test")
        self.assertEqual(cko.elements_added, 1)
        cko.add("this is another test")
        self.assertEqual(cko.elements_added, 2)
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)
        self.assertEqual(cko.unique_elements, 3)
        cko.add("this is a test")
        cko.add("this is a test")
        cko.add("this is a test")
        self.assertEqual(cko.elements_added, 6)
        self.assertEqual(cko.unique_elements, 3)

        res = cko.remove("this is another test")
        self.assertEqual(res, 0)  # the count after removing its only copy
        self.assertEqual(cko.elements_added, 5)
        self.assertEqual(cko.unique_elements, 2)

        self.assertTrue(cko.check("this is a test"))
        self.assertFalse(cko.check("this is another test"))
        self.assertTrue(cko.check("this is yet another test"))


if __name__ == "__main__":
    unittest.main()
