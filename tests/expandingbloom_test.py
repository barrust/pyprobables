#!/usr/bin/env python3
"""Unittest class"""

import hashlib
import os
import sys
import unittest
from pathlib import Path

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))

from probables import ExpandingBloomFilter, RotatingBloomFilter  # noqa: E402
from probables.exceptions import InitializationError, RotatingBloomFilterError  # noqa: E402
from tests.utilities import NamedTemporaryFile, calc_file_md5, different_hash  # noqa: E402

DELETE_TEMP_FILES = True


class TestExpandingBloomFilter(unittest.TestCase):
    """Test ExpandingBloomFilter"""

    def test_ebf_init(self):
        """test the initialization of an expanding bloom filter"""
        blm = ExpandingBloomFilter(est_elements=10, false_positive_rate=0.05)
        self.assertEqual(blm.expansions, 0)
        self.assertEqual(blm.false_positive_rate, 0.05)
        self.assertEqual(blm.estimated_elements, 10)
        self.assertEqual(blm.elements_added, 0)

    def test_ebf_add_lots(self):
        """test adding "lots" of elements to force the expansion"""
        blm = ExpandingBloomFilter(est_elements=10, false_positive_rate=0.05)
        for i in range(100):
            blm.add(f"{i}", True)
        self.assertEqual(blm.expansions, 9)

    def test_ebf_add_lots_diff_hash(self):
        """test adding "lots" of elements to force the expansion using a different hash"""
        blm = ExpandingBloomFilter(est_elements=10, false_positive_rate=0.05, hash_function=different_hash)
        for i in range(100):
            blm.add(f"{i}", True)
        self.assertEqual(blm.expansions, 9)

    def test_ebf_add_lots_without_force(self):
        """testing adding "lots" but force them to be inserted multiple times"""
        blm = ExpandingBloomFilter(est_elements=10, false_positive_rate=0.05)
        # simulate false positives... notice it didn't grow a few...
        for i in range(120):
            blm.add(f"{i}")
        self.assertEqual(blm.expansions, 8)
        self.assertEqual(blm.elements_added, 120)

    def test_ebf_check(self):
        """ensure that checking the expanding bloom filter works"""
        blm = ExpandingBloomFilter(est_elements=30, false_positive_rate=0.05)
        # expand it out some first!
        for i in range(100):
            blm.add(f"{i}")
        blm.add("this is a test")
        blm.add("this is another test")
        self.assertGreater(blm.expansions, 1)
        self.assertEqual(blm.check("this is a test"), True)
        self.assertEqual(blm.check("this is another test"), True)
        self.assertEqual(blm.check("this is yet another test!"), False)
        self.assertEqual(blm.check("this is not another test"), False)
        self.assertEqual(blm.elements_added, 102)

    def test_ebf_contains(self):
        """ensure that "in" functionality for the expanding bloom filter works"""
        blm = ExpandingBloomFilter(est_elements=30, false_positive_rate=0.05)
        # expand it out some first!
        for i in range(100):
            blm.add(f"{i}")
        blm.add("this is a test")
        blm.add("this is another test")
        self.assertGreater(blm.expansions, 1)
        self.assertEqual("this is a test" in blm, True)
        self.assertEqual("this is another test" in blm, True)
        self.assertEqual("this is yet another test!" in blm, False)
        self.assertEqual("this is not another test" in blm, False)

    def test_ebf_push(self):
        """ensure that we are able to push new Bloom Filters"""
        blm = ExpandingBloomFilter(est_elements=25, false_positive_rate=0.05)
        self.assertEqual(blm.expansions, 0)
        blm.push()
        self.assertEqual(blm.expansions, 1)
        self.assertEqual(blm.elements_added, 0)
        blm.push()
        self.assertEqual(blm.expansions, 2)
        self.assertEqual(blm.elements_added, 0)
        blm.push()
        self.assertEqual(blm.expansions, 3)
        self.assertEqual(blm.elements_added, 0)

    def test_ebf_export(self):
        """basic expanding Bloom Filter export test"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".ebf", delete=DELETE_TEMP_FILES) as fobj:
            blm = ExpandingBloomFilter(est_elements=25, false_positive_rate=0.05)
            blm.export(fobj.name)
            self.assertEqual(calc_file_md5(fobj.name), "eb5769ae9babdf7b37d6ce64d58812bc")

    def test_ebf_bytes(self):
        """basic expanding Bloom Filter export bytes test"""
        blm = ExpandingBloomFilter(est_elements=25, false_positive_rate=0.05)
        self.assertEqual(hashlib.md5(bytes(blm)).hexdigest(), "eb5769ae9babdf7b37d6ce64d58812bc")

    def test_ebf_frombytes(self):
        """expanding Bloom Filter load bytes test"""
        blm = ExpandingBloomFilter(est_elements=25, false_positive_rate=0.05)
        for i in range(105):
            blm.add(str(i))
        bytes_out = bytes(blm)

        blm2 = ExpandingBloomFilter.frombytes(bytes_out)
        self.assertEqual(blm2.expansions, 3)
        self.assertEqual(blm2.false_positive_rate, 0.05000000074505806)
        self.assertEqual(blm2.estimated_elements, 25)
        self.assertEqual(blm2.elements_added, 105)
        self.assertEqual(bytes(blm2), bytes(blm))

        for i in range(105):
            self.assertTrue(blm.check(str(i)))

    def test_ebf_import_empty(self):
        """test that expanding Bloom Filter is correct on import"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".ebf", delete=DELETE_TEMP_FILES) as fobj:
            blm = ExpandingBloomFilter(est_elements=25, false_positive_rate=0.05)
            blm.export(fobj.name)
            self.assertEqual(calc_file_md5(fobj.name), "eb5769ae9babdf7b37d6ce64d58812bc")

            blm2 = ExpandingBloomFilter(filepath=fobj.name)
            for bloom in blm2._blooms:
                self.assertEqual(bloom.elements_added, 0)

    def test_ebf_import_non_empty(self):
        """test expanding Bloom Filter import when non-empty"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".ebf", delete=DELETE_TEMP_FILES) as fobj:
            blm = ExpandingBloomFilter(est_elements=25, false_positive_rate=0.05)
            for i in range(15):
                blm.add(f"{i}")
                blm.push()

            blm.export(fobj.name)

            blm2 = ExpandingBloomFilter(filepath=fobj.name)
            self.assertEqual(blm2.expansions, 15)
            for i in range(15):
                self.assertEqual(f"{i}" in blm2, True)

            # check for things that are not there!
            for i in range(99, 125):
                self.assertEqual(f"{i}" in blm2, False)


class TestExpandingBloomFilterSubclass(unittest.TestCase):
    def test_ebf_frombytes_subclass(self):
        """frombytes on a subclass returns the subclass"""

        class MyExpanding(ExpandingBloomFilter):
            pass

        blm = ExpandingBloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        blm2 = MyExpanding.frombytes(bytes(blm))
        self.assertIs(type(blm2), MyExpanding)
        self.assertTrue(blm2.check("this is a test"))


class TestRotatingBloomFilter(unittest.TestCase):
    """Test RotatingBloomFilter"""

    def test_rbf_init(self):
        """test the initialization of an rotating bloom filter"""
        blm = RotatingBloomFilter(est_elements=10, false_positive_rate=0.05, max_queue_size=10)
        self.assertEqual(blm.expansions, 0)
        self.assertEqual(blm.max_queue_size, 10)

    def test_rbf_rotate(self):
        """test that the bloom filter rotates the first bloom off the stack"""
        blm = RotatingBloomFilter(est_elements=10, false_positive_rate=0.05, max_queue_size=5)
        self.assertEqual(blm.expansions, 0)
        blm.add("test")
        self.assertEqual(blm.expansions, 0)
        for i in range(10):
            blm.add(f"{i}", force=True)
        self.assertEqual(blm.expansions, 1)
        self.assertEqual(blm.current_queue_size, 2)
        self.assertEqual(blm.check("test"), True)

        for i in range(10, 20):
            blm.add(f"{i}", force=True)
        self.assertEqual(blm.check("test"), True)
        self.assertEqual(blm.current_queue_size, 3)

        for i in range(20, 30):
            blm.add(f"{i}", force=True)
        self.assertEqual(blm.check("test"), True)
        self.assertEqual(blm.current_queue_size, 4)

        for i in range(30, 40):
            blm.add(f"{i}", force=True)
        self.assertEqual(blm.check("test"), True)
        self.assertEqual(blm.current_queue_size, 5)

        for i in range(40, 50):
            blm.add(f"{i}", force=True)
        self.assertEqual(blm.check("test"), False)  # it should roll off
        self.assertEqual(blm.current_queue_size, 5)

        self.assertEqual(blm.elements_added, 51)

    def test_rbf_push_pop(self):
        """test forcing push and pop"""
        blm = RotatingBloomFilter(est_elements=10, false_positive_rate=0.05, max_queue_size=5)
        self.assertEqual(blm.current_queue_size, 1)
        blm.add("test")
        blm.push()
        self.assertEqual(blm.current_queue_size, 2)
        self.assertEqual("test" in blm, True)
        blm.push()
        self.assertEqual(blm.current_queue_size, 3)
        self.assertEqual("test" in blm, True)
        blm.push()
        self.assertEqual(blm.current_queue_size, 4)
        self.assertEqual("test" in blm, True)
        blm.push()
        self.assertEqual(blm.current_queue_size, 5)
        self.assertEqual("test" in blm, True)
        blm.push()
        self.assertEqual(blm.current_queue_size, 5)
        self.assertEqual("test" in blm, False)

        # test popping
        blm.add("that")
        blm.pop()
        self.assertEqual(blm.current_queue_size, 4)
        self.assertEqual("that" in blm, True)
        blm.pop()
        self.assertEqual(blm.current_queue_size, 3)
        self.assertEqual("that" in blm, True)
        blm.pop()
        self.assertEqual(blm.current_queue_size, 2)
        self.assertEqual("that" in blm, True)
        blm.pop()
        self.assertEqual(blm.current_queue_size, 1)
        self.assertEqual("that" in blm, True)

    def test_rbf_pop_exception(self):
        """ensure the correct exception is thrown"""
        blm = RotatingBloomFilter(est_elements=10, false_positive_rate=0.05, max_queue_size=5)
        self.assertRaises(RotatingBloomFilterError, lambda: blm.pop())

    def test_rbf_pop_exception_msg(self):
        """rotating bloom filter error: check the resulting error message"""
        blm = RotatingBloomFilter(est_elements=10, false_positive_rate=0.05, max_queue_size=5)
        try:
            blm.pop()
        except RotatingBloomFilterError as ex:
            msg = "Popping a Bloom Filter will result in an unusable system!"
            self.assertEqual(str(ex), msg)
        except:  # noqa: E722
            self.assertEqual(True, False)

    def test_rfb_basic_export(self):
        """basic rotating Bloom Filter export test"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".rbf", delete=DELETE_TEMP_FILES) as fobj:
            blm = RotatingBloomFilter(est_elements=25, false_positive_rate=0.05)
            blm.export(fobj.name)
            self.assertEqual(calc_file_md5(fobj.name), "eb5769ae9babdf7b37d6ce64d58812bc")

    def test_rfb_basic_bytes(self):
        """basic rotating Bloom Filter export bytes test"""
        blm = RotatingBloomFilter(est_elements=25, false_positive_rate=0.05)
        self.assertEqual(hashlib.md5(bytes(blm)).hexdigest(), "eb5769ae9babdf7b37d6ce64d58812bc")

    def test_rfb_from_bytes(self):
        """basic rotating Bloom Filter export bytes test"""
        blm = RotatingBloomFilter(est_elements=25, false_positive_rate=0.05, max_queue_size=3)
        for i in range(105):
            blm.add(str(i))
        bytes_out = bytes(blm)

        blm2 = RotatingBloomFilter.frombytes(bytes_out, max_queue_size=3)
        self.assertEqual(blm2.expansions, 2)
        self.assertEqual(blm2.false_positive_rate, 0.05000000074505806)
        self.assertEqual(blm2.estimated_elements, 25)
        self.assertEqual(blm2.elements_added, 105)
        self.assertEqual(blm2.current_queue_size, 3)
        self.assertEqual(bytes(blm2), bytes(blm))
        for i in range(105):
            self.assertEqual(blm.check(str(i)), blm2.check(str(i)))

    def test_rbf_import_empty(self):
        """test that rotating Bloom Filter is correct on import"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".rbf", delete=DELETE_TEMP_FILES) as fobj:
            blm = RotatingBloomFilter(est_elements=25, false_positive_rate=0.05)
            blm.export(fobj.name)
            self.assertEqual(calc_file_md5(fobj.name), "eb5769ae9babdf7b37d6ce64d58812bc")

            blm2 = ExpandingBloomFilter(filepath=fobj.name)
            for bloom in blm2._blooms:
                self.assertEqual(bloom.elements_added, 0)

    def test_rbf_non_basic_import(self):
        """test that the imported rotating Bloom filter is correct"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".rbf", delete=DELETE_TEMP_FILES) as fobj:
            blm = RotatingBloomFilter(est_elements=25, false_positive_rate=0.05)
            for i in range(15):
                blm.add(f"{i}")
                blm.push()
            blm.export(fobj.name)

            blm2 = RotatingBloomFilter(filepath=fobj.name)
            # test those that should be popped off...
            for i in range(5):
                self.assertEqual(f"{i}" in blm2, False)
            # test things that would not be popped
            for i in range(6, 15):
                self.assertEqual(f"{i}" in blm2, True)
            self.assertEqual(blm2.current_queue_size, 10)
            self.assertEqual(blm2.expansions, 9)
            self.assertEqual(blm2.elements_added, 15)


class TestRotatingBloomFilterLoad(unittest.TestCase):
    def _queue_of_four(self):
        blm = RotatingBloomFilter(est_elements=10, false_positive_rate=0.1, max_queue_size=5)
        for i in range(40):
            blm.add(str(i))
        self.assertEqual(blm.current_queue_size, 4)
        return blm

    def test_rbf_invalid_max_queue_size(self):
        """max_queue_size must be an integer of at least 1 (0 dropped every Bloom Filter; add raised IndexError)"""
        data = bytes(self._queue_of_four())
        for size in (0, -1, 1.5, True, "2", None):
            with self.subTest(size=size):
                self.assertRaises(
                    InitializationError,
                    lambda s=size: RotatingBloomFilter(est_elements=10, false_positive_rate=0.1, max_queue_size=s),
                )
                self.assertRaises(
                    InitializationError, lambda s=size: RotatingBloomFilter.frombytes(data, max_queue_size=s)
                )
        blm = RotatingBloomFilter(est_elements=10, false_positive_rate=0.1, max_queue_size=1)
        blm.add("test")
        self.assertTrue(blm.check("test"))

    def test_rbf_frombytes_trims_queue(self):
        """loading with a smaller max_queue_size keeps only the newest Bloom Filters"""
        blm = self._queue_of_four()
        loaded = RotatingBloomFilter.frombytes(bytes(blm), max_queue_size=2)
        self.assertEqual(loaded.current_queue_size, 2)
        self.assertTrue(loaded.check("39"))  # newest elements are kept
        self.assertFalse(loaded.check("0"))  # oldest Bloom Filters were dropped

    def test_rbf_load_file_trims_queue(self):
        """loading a file with a smaller max_queue_size keeps only the newest Bloom Filters"""
        blm = self._queue_of_four()
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".rbf", delete=DELETE_TEMP_FILES) as fobj:
            blm.export(fobj.name)
            loaded = RotatingBloomFilter(filepath=fobj.name, max_queue_size=2)
        self.assertEqual(loaded.current_queue_size, 2)
        self.assertTrue(loaded.check("39"))

    def test_rbf_frombytes_subclass(self):
        """frombytes on a subclass returns the subclass"""

        class MyRotating(RotatingBloomFilter):
            pass

        loaded = MyRotating.frombytes(bytes(self._queue_of_four()), max_queue_size=5)
        self.assertIs(type(loaded), MyRotating)


class TestExpandingBloomFilterReviewFixes(unittest.TestCase):
    """Regression tests for issues found in code review"""

    def test_rotating_rotates_when_over_estimate(self):
        """a newest filter over its estimate rotates on the next add (it never rotated again)"""
        blm = RotatingBloomFilter(est_elements=10, false_positive_rate=0.05, max_queue_size=3)
        for i in range(9):
            blm.add(str(i))
        blm._blooms[-1].elements_added = 11
        blm.add("next")
        self.assertEqual(2, blm.current_queue_size)
        self.assertEqual(1, blm._blooms[-1].elements_added)

    def test_load_calculates_parameters_once(self):
        """loading many stored filters calculates their parameters once"""
        from probables.blooms.bloom import BloomFilter

        blm = ExpandingBloomFilter(est_elements=20, false_positive_rate=0.05)
        for i in range(500):
            blm.add(str(i))
        self.assertGreater(blm.expansions, 10)
        data = bytes(blm)

        calls = []
        original = BloomFilter._get_optimized_params.__func__  # type: ignore

        def counting(cls, est_elements, false_positive_rate):
            calls.append(est_elements)
            return original(cls, est_elements, false_positive_rate)

        BloomFilter._get_optimized_params = classmethod(counting)  # type: ignore
        try:
            restored = ExpandingBloomFilter.frombytes(data)
        finally:
            BloomFilter._get_optimized_params = classmethod(original)  # type: ignore
        self.assertEqual(1, calls.count(20))  # once for all stored filters, not once each
        self.assertEqual(data, bytes(restored))


class TestExpandingBloomFilterLoadValidation(unittest.TestCase):
    def test_ebf_frombytes_wrong_size(self):
        """truncated data, or a plain Bloom Filter's export, raises InitializationError"""
        from probables import BloomFilter

        blm = ExpandingBloomFilter(est_elements=10, false_positive_rate=0.05)
        for i in range(25):
            blm.add(str(i))
        data = bytes(blm)
        bloom_data = bytes(BloomFilter(est_elements=10, false_positive_rate=0.05))
        for bad in (data[3:], data + b"\x00", bloom_data, b""):
            with self.subTest(size=len(bad)):
                self.assertRaises(InitializationError, ExpandingBloomFilter.frombytes, bad)
                self.assertRaises(InitializationError, RotatingBloomFilter.frombytes, bad, max_queue_size=5)


if __name__ == "__main__":
    unittest.main()
