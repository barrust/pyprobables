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

from probables import CuckooFilter, CuckooFilterFullError, InitializationError  # noqa: E402
from probables.hashes import fnv_1a  # noqa: E402
from tests.utilities import NamedTemporaryFile, calc_file_md5, fixed_cuckoo_seed  # noqa: E402

DELETE_TEMP_FILES = True

# these tests depend on where keys land, so they use seed 0 (the layout without a seed); see cuckoo_seed_test.py
_FIXED_SEED = fixed_cuckoo_seed()


def setUpModule():
    _FIXED_SEED.start()


def tearDownModule():
    _FIXED_SEED.stop()


class TestCuckooFilter(unittest.TestCase):
    """base Cuckoo Filter test"""

    def test_cuckoo_filter_default(self):
        """test cuckoo filter default properties"""
        cko = CuckooFilter()
        self.assertEqual(10000, cko.capacity)
        self.assertEqual(4, cko.bucket_size)
        self.assertEqual(500, cko.max_swaps)
        self.assertEqual(2, cko.expansion_rate)
        self.assertEqual(True, cko.auto_expand)
        self.assertEqual(4, cko.fingerprint_size)

    def test_cuckoo_filter_diff(self):
        """test cuckoo filter non-standard properties"""
        cko = CuckooFilter(
            capacity=100,
            bucket_size=2,
            max_swaps=5,
            expansion_rate=4,
            finger_size=2,
            auto_expand=False,
        )
        self.assertEqual(100, cko.capacity)
        self.assertEqual(2, cko.bucket_size)
        self.assertEqual(5, cko.max_swaps)
        self.assertEqual(4, cko.expansion_rate)
        self.assertEqual(False, cko.auto_expand)
        self.assertEqual(2, cko.fingerprint_size)
        self.assertTrue(isinstance(cko.fingerprint_size, int))

    def test_cuckoo_filter_add(self):
        """test adding to the cuckoo filter"""
        cko = CuckooFilter()
        cko.add("this is a test")
        self.assertEqual(cko.elements_added, 1)
        cko.add("this is another test")
        self.assertEqual(cko.elements_added, 2)
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)

    def test_cuckoo_filter_diff_hash(self):
        """test using a different hash function"""

        def my_hash(key: str | bytes, depth: int = 1) -> int:
            """fake hash"""
            k = key if isinstance(key, bytes) else key.encode("utf-8")
            return int(hashlib.sha512(k).hexdigest(), 16)

        cko = CuckooFilter(
            capacity=100,
            bucket_size=2,
            max_swaps=15,
            expansion_rate=4,
            finger_size=2,
            auto_expand=False,
            hash_function=my_hash,
        )
        for i in range(50):
            cko.add(f"this is a test - {i}")

        for i in range(50):
            self.assertTrue(f"this is a test - {i}" in cko)

    def test_cuckoo_filter_remove(self):
        """test removing from the cuckoo filter"""
        cko = CuckooFilter()
        cko.add("this is a test")
        self.assertEqual(cko.elements_added, 1)
        cko.add("this is another test")
        self.assertEqual(cko.elements_added, 2)
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)

        res = cko.remove("this is a test")
        self.assertTrue(res)
        self.assertEqual(cko.elements_added, 2)
        self.assertFalse(cko.check("this is a test"))
        self.assertTrue(cko.check("this is another test"))
        self.assertTrue(cko.check("this is yet another test"))

    def test_cuckoo_filter_remove_miss(self):
        """test removing from the cuckoo filter when not present"""
        cko = CuckooFilter()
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

    def test_cuckoo_filter_lots(self):
        """test inserting lots into the cuckoo filter"""
        cko = CuckooFilter(capacity=100, bucket_size=2, max_swaps=100)
        for i in range(125):
            cko.add(str(i))
        self.assertEqual(cko.elements_added, 125)

    def test_cuckoo_filter_full(self):
        """test inserting until cuckoo filter is full"""

        def runner():
            """runner"""
            cko = CuckooFilter(capacity=100, bucket_size=2, max_swaps=100, auto_expand=False)
            for i in range(250):  # more keys than the 200 slots
                cko.add(str(i))

        self.assertRaises(CuckooFilterFullError, runner)

    def test_cuckoo_filter_fing_size(self):
        """test bad fingerprint size < 1"""

        def runner():
            """runner"""
            CuckooFilter(capacity=100, bucket_size=2, finger_size=0)

        self.assertRaises(ValueError, runner)

    def test_cuckoo_filter_fing_size_2(self):
        """test bad fingerprint size > 4"""

        def runner():
            """runner"""
            CuckooFilter(capacity=100, bucket_size=2, finger_size=5)

        self.assertRaises(ValueError, runner)

    def test_cuckoo_filter_fing_size_3(self):
        """test valid fingerprint size"""
        try:
            CuckooFilter(capacity=100, bucket_size=2, finger_size=1)
        except ValueError:
            self.assertEqual(True, False)
        self.assertEqual(True, True)

    def test_cuckoo_filter_fing_msg(self):
        """test valid fingerprint size message"""

        def runner():
            """runner"""
            CuckooFilter(capacity=100, bucket_size=2, finger_size=5)

        self.assertRaises(ValueError, runner)
        try:
            runner()
        except ValueError as ex:
            msg = "CuckooFilter: fingerprint size must be between 1 and 4"
            self.assertEqual(str(ex), msg)

    def test_cuckoo_full_msg(self):
        """test exception message for full cuckoo filter"""
        try:
            cko = CuckooFilter(capacity=100, bucket_size=2, max_swaps=100, auto_expand=False)
            for i in range(250):  # more keys than the 200 slots
                cko.add(str(i))
        except CuckooFilterFullError as ex:
            self.assertEqual(str(ex), "The CuckooFilter is currently full")
        else:
            self.assertEqual(True, False)

    def test_cuckoo_filter_full_preserves_elements(self):
        """test that a failed insertion does not remove previously added elements"""
        self.addCleanup(random.setstate, random.getstate())
        random.seed(0)
        cko = CuckooFilter(capacity=4, bucket_size=1, max_swaps=1, auto_expand=False)
        added = []
        with self.assertRaises(CuckooFilterFullError):
            for i in range(10):  # more keys than the 4 slots
                cko.add(f"k{i}")
                added.append(f"k{i}")
        self.assertEqual(len(added), cko.elements_added)
        for key in added:
            self.assertTrue(cko.check(key))

    def test_cuckoo_filter_expand_keeps_elements(self):
        """test that expanding a full filter keeps every element and adds a table"""
        self.addCleanup(random.setstate, random.getstate())
        random.seed(0)
        cko = CuckooFilter(capacity=4, bucket_size=1, max_swaps=1)
        added = [f"k{i}" for i in range(40)]
        for key in added:
            cko.add(key)
        self.assertGreater(cko.layers, 1)
        self.assertEqual(4 * 2 ** (cko.layers - 1), cko.capacity)
        self.assertEqual(len(added), cko.elements_added)
        for key in added:
            self.assertTrue(cko.check(key))

    def test_cuckoo_idx(self):
        """test that either bucket and the fingerprint give the other bucket"""
        cko = CuckooFilter(capacity=100, bucket_size=2, max_swaps=5)
        layer = cko._layers[0]
        for txt in ["this is a test"] + [str(i) for i in range(500)]:
            hash_val = cko._key_hash(txt)
            fingerprint, idx_1, idx_2 = layer.locate(cko._index_hash(hash_val))
            self.assertEqual(idx_2, layer.alternate(idx_1, fingerprint))
            self.assertEqual(idx_1, layer.alternate(idx_2, fingerprint))

    def test_cuckoo_filter_check(self):
        """test checking if element in cuckoo filter"""
        cko = CuckooFilter()
        cko.add("this is a test")
        cko.add("this is another test")
        cko.add("this is yet another test")
        self.assertEqual(cko.check("this is a test"), True)
        self.assertEqual(cko.check("this is another test"), True)
        self.assertEqual(cko.check("this is yet another test"), True)
        self.assertEqual(cko.check("this is not another test"), False)
        self.assertEqual(cko.check("this is not a test"), False)

    def test_cuckoo_filter_in(self):
        """test checking using 'in' cuckoo filter"""
        cko = CuckooFilter()
        cko.add("this is a test")
        cko.add("this is another test")
        cko.add("this is yet another test")
        self.assertEqual("this is a test" in cko, True)
        self.assertEqual("this is another test" in cko, True)
        self.assertEqual("this is yet another test" in cko, True)
        self.assertEqual("this is not another test" in cko, False)
        self.assertEqual("this is not a test" in cko, False)

    def test_cuckoo_filter_dup_add(self):
        """test adding same item multiple times cuckoo filter"""
        cko = CuckooFilter()
        cko.add("this is a test")
        cko.add("this is another test")
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)
        cko.add("this is a test")
        cko.add("this is another test")
        cko.add("this is yet another test")
        self.assertEqual(cko.elements_added, 3)

    def test_cuckoo_filter_l_fact(self):
        """test the load factor of the cuckoo filter"""
        cko = CuckooFilter(capacity=100, bucket_size=2, max_swaps=10)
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

    def test_cuckoo_filter_export(self):
        """test exporting a cuckoo filter"""
        md5sum = "ed7d80b4ad9945fe2bb04c8fd5437598"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
            cko = CuckooFilter()
            for i in range(1000):
                cko.add(str(i))
            cko.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5sum, md5_out)

    def test_cuckoo_filter_bytes(self):
        """test exporting a cuckoo filter to bytes"""
        md5sum = "ed7d80b4ad9945fe2bb04c8fd5437598"
        cko = CuckooFilter()
        for i in range(1000):
            cko.add(str(i))
        md5_out = hashlib.md5(bytes(cko)).hexdigest()
        self.assertEqual(md5sum, md5_out)

    def test_cuckoo_filter_frombytes(self):
        """test initializing a cuckoo filter from bytes"""
        cko = CuckooFilter()
        for i in range(1000):
            cko.add(str(i))
        bytes_out = bytes(cko)

        cko2 = CuckooFilter.frombytes(bytes_out)
        self.assertEqual(bytes_out, bytes(cko2))

        for i in range(1000):
            self.assertTrue(cko2.check(str(i)))
        self.assertFalse(cko2.check("9999"))

    def test_cuckoo_filter_frombytes_error_rate(self):
        """test that the error rate matches the loaded bucket size"""
        cko = CuckooFilter(capacity=100, bucket_size=8)
        cko2 = CuckooFilter.frombytes(bytes(cko))
        self.assertEqual(cko.error_rate, cko2.error_rate)

    def test_cuckoo_filter_zero_fingerprint(self):
        """test that an element whose hash bits are all 0 is kept when exported and loaded"""
        self.assertEqual(fnv_1a("50") & 0xFF, 0)
        cko = CuckooFilter(capacity=100, finger_size=1)
        cko.add("50")
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
            cko.export(fobj.name)
            ckf = CuckooFilter(filepath=fobj.name, finger_size=1)
        self.assertEqual(ckf.check("50"), True)
        self.assertEqual(ckf.elements_added, 1)
        self.assertTrue(ckf.remove("50"))
        self.assertEqual(ckf.elements_added, 0)

    def test_cuckoo_filter_load(self):
        """test loading a saved cuckoo filter"""
        md5sum = "ed7d80b4ad9945fe2bb04c8fd5437598"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
            cko = CuckooFilter()
            for i in range(1000):
                cko.add(str(i))
            cko.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5sum, md5_out)

            ckf = CuckooFilter(filepath=fobj.name)
            for i in range(1000):
                self.assertTrue(ckf.check(str(i)))

            self.assertEqual(10000, ckf.capacity)
            self.assertEqual(4, ckf.bucket_size)
            self.assertEqual(500, ckf.max_swaps)
            self.assertEqual(0.025, ckf.load_factor)

    def test_cuckoo_filter_unload(self):
        """test failing to load a saved cuckoo filter"""

        def runner():
            """runner"""
            CuckooFilter(filepath="./test.cko")

        self.assertRaises(InitializationError, runner)
        try:
            runner()
        except InitializationError as ex:
            msg = "CuckooFilter: failed to load provided file"
            self.assertEqual(str(ex), msg)

    def test_cuckoo_filter_expand_els(self):
        """test out the expansion of the cuckoo filter"""
        cko = CuckooFilter()
        for i in range(200):
            cko.add(str(i))
        cko.expand()
        for i in range(200):
            self.assertTrue(cko.check(str(i)))
        self.assertEqual(20000, cko.capacity)

    def test_cuckoo_filter_auto_expand(self):
        """test inserting until cuckoo filter is full"""
        cko = CuckooFilter(capacity=100, bucket_size=2, max_swaps=100)
        for i in range(375):  # this would fail if it doesn't expand
            cko.add(str(i))
        self.assertGreater(cko.layers, 1)
        self.assertGreaterEqual(cko.capacity, 200)  # 375 keys need at least 188 buckets of 2
        self.assertEqual(375, cko.elements_added)
        for i in range(375):
            self.assertTrue(cko.check(str(i)))

    def test_cuckoo_filter_str(self):
        """test the str representation of the cuckoo filter"""
        cko = CuckooFilter(capacity=100, bucket_size=2, max_swaps=100)
        for i in range(75):
            cko.add(str(i))
        msg = (
            "CuckooFilter:\n"
            "\tCapacity: 100\n"
            "\tTotal Bins: 200\n"
            "\tLoad Factor: 37.5%\n"
            "\tInserted Elements: 75\n"
            "\tMax Swaps: 100\n"
            "\tExpansion Rate: 2\n"
            "\tAuto Expand: True"
        )
        self.assertEqual(str(cko), msg)

    def test_invalid_capacity(self):
        """test invalid capacity"""

        def runner():
            """runner"""
            CuckooFilter(capacity=-100)

        self.assertRaises(InitializationError, runner)
        msg = "CuckooFilter: capacity, bucket_size, and max_swaps must be an integer greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_invalid_buckets(self):
        """test invalid buckets"""

        def runner():
            """runner"""
            CuckooFilter(bucket_size=0)

        self.assertRaises(InitializationError, runner)
        msg = "CuckooFilter: capacity, bucket_size, and max_swaps must be an integer greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_invalid_swaps(self):
        """test invalid swaps"""

        def runner():
            """runner"""
            CuckooFilter(max_swaps=0)

        self.assertRaises(InitializationError, runner)
        msg = "CuckooFilter: capacity, bucket_size, and max_swaps must be an integer greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_invalid_capacity_2(self):
        """test invalid capacity (2)"""

        def runner():
            """runner"""
            CuckooFilter(capacity="abc")  # type: ignore

        self.assertRaises(InitializationError, runner)
        msg = "CuckooFilter: capacity, bucket_size, and max_swaps must be an integer greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_invalid_buckets_2(self):
        """test invalid buckets (2)"""

        def runner():
            """runner"""
            CuckooFilter(bucket_size=[0])  # type: ignore

        self.assertRaises(InitializationError, runner)
        msg = "CuckooFilter: capacity, bucket_size, and max_swaps must be an integer greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_invalid_swaps_2(self):
        """test invalid swaps (2)"""

        def runner():
            """runner"""
            CuckooFilter(max_swaps=None)  # type: ignore

        self.assertRaises(InitializationError, runner)
        msg = "CuckooFilter: capacity, bucket_size, and max_swaps must be an integer greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)


class TestCuckooFilterErrorRate(unittest.TestCase):
    """Test Cuckoo Filter using Error Rate"""

    def test_cuckoo_filter_er_default(self):
        """test cuckoo filter default properties"""
        cko = CuckooFilter.init_error_rate(0.00001)
        self.assertEqual(10000, cko.capacity)
        self.assertEqual(4, cko.bucket_size)
        self.assertEqual(500, cko.max_swaps)
        self.assertEqual(2, cko.expansion_rate)
        self.assertEqual(True, cko.auto_expand)
        self.assertEqual(3, cko.fingerprint_size)
        self.assertEqual(21, cko.fingerprint_size_bits)
        self.assertEqual(0.00001, cko.error_rate)

    def test_cuckoo_filter_er_add_check(self):
        """test adding to the cuckoo filter"""
        cko = CuckooFilter.init_error_rate(0.00001)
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

    def test_cuckoo_filter_er_export(self):
        """test exporting a cuckoo filter"""
        md5sum = "0b322a3781cb8e45c30b75fd7fa3acd0"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
            cko = CuckooFilter.init_error_rate(0.00001)
            for i in range(1000):
                cko.add(str(i))
            cko.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5sum, md5_out)

    def test_cuckoo_filter_load(self):
        """test loading a saved cuckoo filter"""
        md5sum = "0b322a3781cb8e45c30b75fd7fa3acd0"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cko", delete=DELETE_TEMP_FILES) as fobj:
            cko = CuckooFilter.init_error_rate(0.00001)
            for i in range(1000):
                cko.add(str(i))
            cko.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5sum, md5_out)

            ckf = CuckooFilter.load_error_rate(error_rate=0.00001, filepath=fobj.name)
            for i in range(1000):
                self.assertTrue(ckf.check(str(i)))

            self.assertEqual(10000, ckf.capacity)
            self.assertEqual(4, ckf.bucket_size)
            self.assertEqual(500, ckf.max_swaps)
            self.assertEqual(2, ckf.expansion_rate)
            self.assertEqual(True, ckf.auto_expand)
            self.assertEqual(3, ckf.fingerprint_size)
            self.assertEqual(21, ckf.fingerprint_size_bits)
            self.assertEqual(0.00001, ckf.error_rate)
            self.assertEqual(0.025, ckf.load_factor)

    def test_cuckoo_filter_er_bytes(self):
        """test exporting a cuckoo filter to bytes"""
        md5sum = "0b322a3781cb8e45c30b75fd7fa3acd0"
        cko = CuckooFilter.init_error_rate(0.00001)
        for i in range(1000):
            cko.add(str(i))
        md5_out = hashlib.md5(bytes(cko)).hexdigest()
        self.assertEqual(md5sum, md5_out)

    def test_cuckoo_filter_er_frombytes(self):
        """test initializing a cuckoo filter frombytes"""
        cko = CuckooFilter.init_error_rate(0.00001)
        for i in range(1000):
            cko.add(str(i))
        bytes_out = bytes(cko)

        cko2 = CuckooFilter.frombytes(bytes_out, error_rate=0.00001)
        self.assertEqual(bytes_out, bytes(cko2))

        for i in range(1000):
            self.assertTrue(cko2.check(str(i)))
        self.assertFalse(cko2.check("9999"))


if __name__ == "__main__":
    unittest.main()
