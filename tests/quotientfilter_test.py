#!/usr/bin/env python3
"""Unittest class"""

import itertools
import os
import random
import sys
import unittest
from pathlib import Path

from probables.exceptions import QuotientFilterError, SimilarityError

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))
from probables import CountingQuotientFilter, QuotientFilter  # noqa: E402
from probables.hashes import fnv_1a, hll_hash64  # noqa: E402
from tests.utilities import NamedTemporaryFile  # noqa: E402

DELETE_TEMP_FILES = True


class TestQuotientFilter(unittest.TestCase):
    """Test the default quotient filter implementation"""

    def test_qf_init(self):
        "test initializing a blank quotient filter"
        qf = QuotientFilter()

        self.assertEqual(qf.bits_per_elm, 16)
        self.assertEqual(qf.quotient, 20)
        self.assertEqual(qf.remainder, 12)
        self.assertEqual(qf.elements_added, 0)
        self.assertEqual(qf.size, 1048576)  # 2**qf.quotient

        qf = QuotientFilter(quotient=8)

        self.assertEqual(qf.bits_per_elm, 32)
        self.assertEqual(qf.quotient, 8)
        self.assertEqual(qf.remainder, 24)
        self.assertEqual(qf.elements_added, 0)
        self.assertEqual(qf.size, 256)  # 2**qf.quotient
        self.assertTrue(qf.auto_expand)

        qf = QuotientFilter(quotient=24, auto_expand=False)

        self.assertEqual(qf.bits_per_elm, 8)
        self.assertEqual(qf.quotient, 24)
        self.assertEqual(qf.remainder, 8)
        self.assertEqual(qf.elements_added, 0)
        self.assertEqual(qf.size, 16777216)  # 2**qf.quotient
        self.assertFalse(qf.auto_expand)

        # reset auto_expand
        qf.auto_expand = True
        self.assertTrue(qf.auto_expand)

    def test_qf_add_check(self):
        "test that the qf is able to add and check elements"
        qf = QuotientFilter(quotient=8)

        for i in range(0, 200, 2):
            qf.add(str(i))
        self.assertEqual(qf.elements_added, 100)
        self.assertEqual(qf.load_factor, 100 / qf.size)
        found_no = False
        for i in range(0, 200, 2):
            if not qf.check(str(i)):
                found_no = True
        self.assertFalse(found_no)

        for i in range(1, 200, 2):
            print(i)
            self.assertFalse(qf.check(str(i)))

        self.assertEqual(qf.elements_added, 100)

    def test_qf_add_check_in(self):
        "test that the qf is able to add and check elements using `in`"
        qf = QuotientFilter(quotient=8)

        for i in range(0, 200, 2):
            qf.add(str(i))
        self.assertEqual(qf.elements_added, 100)

        found_no = False
        for i in range(0, 200, 2):
            if str(i) not in qf:
                found_no = True
        self.assertFalse(found_no)

        for i in range(1, 200, 2):
            print(i)
            self.assertFalse(str(i) in qf)

        self.assertEqual(qf.elements_added, 100)

    def test_qf_init_errors(self):
        """test quotient filter initialization errors"""
        self.assertRaises(QuotientFilterError, lambda: QuotientFilter(quotient=2))
        self.assertRaises(QuotientFilterError, lambda: QuotientFilter(quotient=32))

    def test_qf_key_hash(self):
        """key_hash gives the value the *_alt methods take, including with a custom hash function"""
        from probables import CountingQuotientFilter

        self.assertEqual(QuotientFilter(quotient=8).key_hash("a"), hll_hash64("a") & 0xFFFFFFFF)

        def custom(key, seed=0):
            return fnv_1a(key, seed + 7)

        for cls in (QuotientFilter, CountingQuotientFilter):
            qf = cls(quotient=8, hash_function=custom)
            qf.add_alt(qf.key_hash("a"))
            self.assertTrue(qf.check("a"))
            self.assertIn(qf.key_hash("a"), [h if isinstance(h, int) else h[0] for h in qf.get_hashes()])

    def test_qf_wide_hash_does_not_cluster(self):
        """a 64 bit hash is mixed before its lower bits are used (fnv_1a's lower bits made 1771-slot clusters)"""
        qf = QuotientFilter(quotient=12, auto_expand=False, hash_function=fnv_1a)
        for i in range(2500):
            qf.add(str(i))
        longest = run = 0
        for i in range(qf.size):
            run = 0 if qf._is_empty_element(i) else run + 1
            longest = max(longest, run)
        self.assertLess(longest, 200)

    def test_qf_retrieve_hashes(self):
        """test retrieving hashes back from the quotient filter"""
        qf = QuotientFilter(quotient=8, auto_expand=False)
        hashes = []
        for i in range(255):
            hashes.append(hll_hash64(str(i)) & 0xFFFFFFFF)  # the default fnv_1a, mixed, lower 32 bits
            qf.add(str(i))
        self.assertEqual(qf.size, 256)
        self.assertEqual(qf.load_factor, 255 / qf.size)
        out_hashes = qf.get_hashes()
        self.assertEqual(qf.elements_added, len(out_hashes))
        self.assertEqual(set(hashes), set(out_hashes))

    def test_qf_resize(self):
        """test resizing the quotient filter"""
        qf = QuotientFilter(quotient=8, auto_expand=False)
        for i in range(200):
            qf.add(str(i))

        self.assertEqual(qf.elements_added, 200)
        self.assertEqual(qf.load_factor, 200 / qf.size)
        self.assertEqual(qf.quotient, 8)
        self.assertEqual(qf.remainder, 24)
        self.assertEqual(qf.bits_per_elm, 32)
        self.assertFalse(qf.auto_expand)

        self.assertRaises(QuotientFilterError, lambda: qf.resize(7))  # should be too small to fit

        qf.resize(17)
        self.assertEqual(qf.elements_added, 200)
        self.assertEqual(qf.load_factor, 200 / qf.size)
        self.assertEqual(qf.quotient, 17)
        self.assertEqual(qf.remainder, 15)
        self.assertEqual(qf.bits_per_elm, 16)
        # ensure everything is still accessable
        for i in range(200):
            self.assertTrue(qf.check(str(i)))

    def test_qf_auto_resize(self):
        """test resizing the quotient filter automatically"""
        qf = QuotientFilter(quotient=8, auto_expand=True)
        self.assertEqual(qf.max_load_factor, 0.85)
        self.assertEqual(qf.elements_added, 0)
        self.assertEqual(qf.load_factor, 0 / qf.size)
        self.assertEqual(qf.quotient, 8)
        self.assertEqual(qf.remainder, 24)
        self.assertEqual(qf.bits_per_elm, 32)
        self.assertTrue(qf.auto_expand)

        for i in range(220):
            qf.add(str(i))

        self.assertEqual(qf.max_load_factor, 0.85)
        self.assertEqual(qf.elements_added, 220)
        self.assertEqual(qf.load_factor, 220 / qf.size)
        self.assertEqual(qf.quotient, 9)
        self.assertEqual(qf.remainder, 23)
        self.assertEqual(qf.bits_per_elm, 32)

    def test_qf_auto_resize_changed_max_load_factor(self):
        """test resizing the quotient filter with a different load factor"""
        qf = QuotientFilter(quotient=8, auto_expand=True)
        self.assertEqual(qf.max_load_factor, 0.85)
        self.assertTrue(qf.auto_expand)
        qf.max_load_factor = 0.65
        self.assertEqual(qf.max_load_factor, 0.65)

        self.assertEqual(qf.elements_added, 0)
        self.assertEqual(qf.load_factor, 0 / qf.size)
        self.assertEqual(qf.quotient, 8)
        self.assertEqual(qf.remainder, 24)
        self.assertEqual(qf.bits_per_elm, 32)
        self.assertTrue(qf.auto_expand)

        for i in range(200):
            qf.add(str(i))

        self.assertEqual(qf.max_load_factor, 0.65)  # expanding keeps the max load factor
        self.assertEqual(qf.elements_added, 200)
        self.assertEqual(qf.load_factor, 200 / qf.size)
        self.assertEqual(qf.quotient, 9)
        self.assertEqual(qf.remainder, 23)
        self.assertEqual(qf.bits_per_elm, 32)

    def test_qf_resize_errors(self):
        """test resizing errors"""

        qf = QuotientFilter(quotient=8, auto_expand=True)
        for i in range(200):
            qf.add(str(i))

        self.assertRaises(QuotientFilterError, lambda: qf.resize(quotient=2))
        self.assertRaises(QuotientFilterError, lambda: qf.resize(quotient=32))
        self.assertRaises(QuotientFilterError, lambda: qf.resize(quotient=6))

    def test_qf_merge(self):
        """test merging two quotient filters together"""
        qf = QuotientFilter(quotient=8, auto_expand=True)
        for i in range(200):
            qf.add(str(i))

        fq = QuotientFilter(quotient=8)
        for i in range(300, 500):
            fq.add(str(i))

        qf.merge(fq)

        for i in range(200):
            self.assertTrue(qf.check(str(i)))
        for i in range(200, 300):
            self.assertFalse(qf.check(str(i)))
        for i in range(300, 500):
            self.assertTrue(qf.check(str(i)))

        self.assertEqual(qf.elements_added, 400)

    def test_qf_merge_error(self):
        """test unable to merge due to inability to grow"""
        qf = QuotientFilter(quotient=8, auto_expand=False)
        for i in range(200):
            qf.add(str(i))

        fq = QuotientFilter(quotient=8)
        for i in range(300, 400):
            fq.add(str(i))

        self.assertRaises(QuotientFilterError, lambda: qf.merge(fq))

        # test mismatch hashes
        def useless_hash(key, seed) -> int:
            return 99999999

        qq = QuotientFilter(quotient=8, hash_function=useless_hash)
        qq.add("999")

        self.assertRaises(SimilarityError, lambda: fq.merge(qq))

    def test_qf_remove_returns_whether_removed(self):
        """remove returns True when the element was removed and False when it was not in the filter"""
        qf = QuotientFilter(quotient=7)
        keys = [str(i) for i in range(90)]  # dense enough to remove from shifted runs and clusters
        for key in keys:
            qf.add(key)
        self.assertFalse(qf.remove("not added"))
        for key in keys:
            self.assertTrue(qf.remove(key))
            self.assertFalse(qf.remove(key))
        self.assertEqual(0, len(qf))

        full = QuotientFilter(quotient=3, auto_expand=False)
        for i in range(full.size):
            full.add_alt(i << full.remainder)
        self.assertEqual(full.size, len(full))
        self.assertTrue(full.remove_alt(0))  # removing from a full table takes its own path
        self.assertFalse(full.remove_alt(0))

    def test_qf_failed_merge_changes_nothing(self):
        """a merge that does not fit raises and leaves the filter as it was (it was partly merged)"""
        qf = QuotientFilter(quotient=3, auto_expand=False)
        for i in range(5):
            qf.add_alt(i << qf.remainder)
        other = QuotientFilter(quotient=3, auto_expand=False)
        for i in range(4):
            other.add_alt((i << other.remainder) | 1)  # 4 new elements, 3 free slots
        before = (qf.get_hashes(), len(qf))
        self.assertRaises(QuotientFilterError, qf.merge, other)
        self.assertEqual(before, (qf.get_hashes(), len(qf)))
        self.assertTrue(qf.validate_metadata())

        other.remove_alt((3 << other.remainder) | 1)  # 3 new elements fit exactly
        qf.merge(other)
        self.assertEqual(8, len(qf))

    def test_qf_resize_is_exact(self):
        """resize to a smaller quotient ends at that quotient, even with auto_expand (it expanded again)"""
        qf = QuotientFilter(quotient=5)
        keys = [str(i) for i in range(15)]
        for key in keys:
            qf.add(key)
        qf.resize(4)  # 15 of 16 slots: over the load factor
        self.assertEqual(4, qf.quotient)
        self.assertTrue(qf.auto_expand)
        self.assertTrue(all(qf.check(key) for key in keys))
        self.assertTrue(qf.validate_metadata())
        qf.add("one more")  # the next add expands
        self.assertEqual(5, qf.quotient)

    def test_qf_remove_missing_elm(self):
        """test removing a missing element"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        qf.remove("~")

        missing_vals = []
        for a in alpha:
            if not qf.check(a):
                missing_vals.append(a)
        self.assertListEqual(missing_vals, [])
        self.assertTrue(qf.validate_metadata())

    def test_qf_remove_cluster_start(self):
        """test removing a cluster start followed by empty"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        qf.remove(".")

        missing_vals = []
        for a in alpha:
            if not qf.check(a):
                missing_vals.append(a)
        self.assertListEqual(missing_vals, ["."])
        self.assertTrue(qf.validate_metadata())

    def test_qf_remove_cluster_start_cluster(self):
        """test removing a cluster start followed by cluster start"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        qf.remove("-")

        missing_vals = []
        for a in alpha:
            if not qf.check(a):
                missing_vals.append(a)
        self.assertListEqual(missing_vals, ["-"])
        self.assertTrue(qf.validate_metadata())

    def test_qf_remove_shifted_run_start_followed_by_empty(self):
        """test removing a shifted run start followed by empty"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        qf.remove("z")

        missing_vals = []
        for a in alpha:
            if not qf.check(a):
                missing_vals.append(a)
        self.assertListEqual(missing_vals, ["z"])
        self.assertTrue(qf.validate_metadata())

    def test_qf_remove_shifted_run_start_followed_continuation(self):
        """test removing a shifted run start followed by continuation"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        qf.remove("y")

        missing_vals = []
        for a in alpha:
            if not qf.check(a):
                missing_vals.append(a)
        self.assertListEqual(missing_vals, ["y"])
        self.assertTrue(qf.validate_metadata())

    def test_qf_remove_shifted_continuation_followed_run_start(self):
        """test removing a shifted continuation followed by run start"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        qf.remove("x")

        missing_vals = []
        for a in alpha:
            if not qf.check(a):
                missing_vals.append(a)
        self.assertListEqual(missing_vals, ["x"])
        self.assertTrue(qf.validate_metadata())

    def test_qf_remove_shifted_run_start_followed_run_start(self):
        """test removing a shifted run start followed by run start"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        qf.remove("a")

        missing_vals = []
        for a in alpha:
            if not qf.check(a):
                missing_vals.append(a)
        self.assertListEqual(missing_vals, ["a"])
        self.assertTrue(qf.validate_metadata())

    def test_qf_remove_cluster_start_followed_continuation_follow_run_start(self):
        """test removing a cluster start followed by continuation putting a run start into a cluster start position"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        qf.remove("d")

        missing_vals = []
        for a in alpha:
            if not qf.check(a):
                missing_vals.append(a)
        self.assertListEqual(missing_vals, ["d"])
        self.assertTrue(qf.validate_metadata())

    def test_qf_remove_full(self):
        """Test removing all elements, but find each one after each removal"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            _hash = qf._hash_func(a, 0)
            print(a, _hash >> qf._r, _hash & ((1 << qf._r) - 1))
            qf.add(a)

        for a in alpha:
            self.assertTrue(qf.check(a), "failed to insert")

        while alpha:
            missing_vals = []
            val = alpha.pop(0)
            qf.remove(val)
            missing_vals = []
            for a in alpha:
                if not qf.check(a):
                    missing_vals.append(a)
            self.assertListEqual(missing_vals, [])
            self.assertTrue(qf.validate_metadata())

    def test_qf_remove_full_random(self):
        """Test removing all elements, but in a random order"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        for a in alpha:
            self.assertTrue(qf.check(a), "failed to insert")
            self.assertTrue(qf.validate_metadata())

        while alpha:
            missing_vals = []
            idx = random.randrange(len(alpha))
            val = alpha.pop(idx)
            qf.remove(val)
            missing_vals = []
            for a in alpha:
                if not qf.check(a):
                    missing_vals.append(a)
            self.assertListEqual(missing_vals, [])
            self.assertTrue(qf.validate_metadata())

    def test_qf_remove_full_random_take_2(self):
        """Test removing all elements, but in a random order - take 2"""
        alpha = [a for a in "abcd.efghij;klm-nopqrs=tuvwxyz"]
        qf = QuotientFilter(quotient=7)
        for a in alpha:
            qf.add(a)

        for a in alpha:
            self.assertTrue(qf.check(a), "failed to insert")

        while alpha:
            missing_vals = []
            idx = random.randrange(len(alpha))
            val = alpha.pop(idx)
            qf.remove(val)
            missing_vals = []
            for a in alpha:
                if not qf.check(a):
                    missing_vals.append(a)
            self.assertListEqual(missing_vals, [])
            self.assertTrue(qf.validate_metadata())

    def test_qf_remove_elements_added(self):
        """Test that removed elements do not count as added"""
        qf = QuotientFilter(quotient=3)
        for i in range(100):
            qf.add(f"test{i}")
            self.assertEqual(qf.elements_added, 1)
            qf.remove("missing")
            self.assertEqual(qf.elements_added, 1)
            qf.remove(f"test{i}")
            self.assertEqual(qf.elements_added, 0)
        self.assertEqual(qf.size, 8)

        qf = QuotientFilter(quotient=3, auto_expand=False)
        for i in range(100):
            qf.add(f"test{i}")
            qf.remove(f"test{i}")
        self.assertEqual(qf.load_factor, 0.0)

    def test_qf_remove_no_empty_locations(self):
        """Test removing from a filter that has no empty locations, filled in many ways"""
        for quotients in itertools.islice(itertools.combinations_with_replacement(range(8), 8), 0, None, 10):
            hashes = [(q << 29) + i for i, q in enumerate(quotients)]
            for removed in hashes:
                qf = QuotientFilter(quotient=3, auto_expand=False)
                for _h in hashes:
                    qf.add_alt(_h)
                self.assertEqual(qf.get_hashes().count(removed), 1)
                qf.remove_alt(removed)
                self.assertFalse(qf.check_alt(removed))
                self.assertListEqual(sorted(qf.get_hashes()), [_h for _h in hashes if _h != removed])
                self.assertEqual(qf.elements_added, 7)

    def test_qf_validate_metadata(self):
        """validate_metadata finds the bit patterns that are never valid"""
        qf = QuotientFilter(quotient=8)
        for i in range(200):
            qf.add(str(i))
        self.assertTrue(qf.validate_metadata())

        empty = next(i for i in range(qf.size) if qf._is_empty_element(i))
        qf._is_continuation[empty] = 1  # 0-1-0
        self.assertFalse(qf.validate_metadata())

        qf = QuotientFilter(quotient=8)
        qf.add("test")
        cluster_start = next(i for i in range(qf.size) if qf._is_cluster_start(i))
        qf._is_continuation[cluster_start] = 1  # 1-1-0
        self.assertFalse(qf.validate_metadata())

    def test_qf_storage_matches_bits_per_elm(self):
        """each remainder is stored in bits_per_elm bits, not a wider type"""
        for quotient, bits in ((3, 32), (15, 32), (16, 16), (20, 16), (23, 16), (24, 8)):
            qf = QuotientFilter(quotient=quotient)
            self.assertEqual(qf.bits_per_elm, bits)
            self.assertEqual(qf._filter.itemsize * 8, bits)
            self.assertGreaterEqual(qf.bits_per_elm, qf.remainder)

    def test_qf_hash_uses_lower_32_bits(self):
        """hashes wider than 32 bits, or negative, use their lower 32 bits instead of raising IndexError"""
        qf = QuotientFilter(quotient=8)
        qf.add_alt(0x1234_5678 + (1 << 40))
        self.assertTrue(qf.check_alt(0x1234_5678))
        self.assertEqual(qf.get_hashes(), [0x1234_5678])
        qf.remove_alt(0x1234_5678 + (5 << 32))
        self.assertEqual(qf.elements_added, 0)

        qf.add_alt(-1)
        self.assertTrue(qf.check_alt(0xFFFF_FFFF))

        qf = QuotientFilter(quotient=8, hash_function=fnv_1a)  # a 64-bit hash
        for i in range(100):
            qf.add(str(i))
        self.assertEqual(qf.elements_added, 100)
        self.assertTrue(all(qf.check(str(i)) for i in range(100)))
        qf.remove("5")
        self.assertFalse(qf.check("5"))

    def test_qf_merge_other_types(self):
        """merging something other than a QuotientFilter raises TypeError"""
        qf = QuotientFilter(quotient=8)
        cqf = CountingQuotientFilter(quotient=8)
        cqf.add("a", 2)
        for other in (cqf, "not a filter", None):
            self.assertRaises(TypeError, lambda o=other: qf.merge(o))
        self.assertEqual(len(qf), 0)

    def test_qf_quotient_must_be_an_integer(self):
        """a quotient that is not an integer raises QuotientFilterError"""
        for bad in (10.0, "10", None):
            self.assertRaises(QuotientFilterError, lambda q=bad: QuotientFilter(quotient=q))
        qf = QuotientFilter(quotient=8)
        self.assertRaises(QuotientFilterError, lambda: qf.resize(9.0))
        self.assertEqual(qf.quotient, 8)

    def test_qf_max_load_factor_validation(self):
        """the max load factor must be greater than 0 and at most 1"""
        qf = QuotientFilter(quotient=8)
        for val in (0, -0.5, 1.01, 2):
            with self.assertRaises(QuotientFilterError):
                qf.max_load_factor = val
        self.assertEqual(qf.max_load_factor, 0.85)
        qf.max_load_factor = 1
        self.assertEqual(qf.max_load_factor, 1.0)

    def test_qf_duplicate_add_does_not_resize(self):
        """adding an element already present does not expand the filter at the load limit"""
        qf = QuotientFilter(quotient=3)
        hashes = [(i << 29) | 7 for i in range(7)]
        for _h in hashes:
            qf.add_alt(_h)
        self.assertGreaterEqual(qf.load_factor, qf.max_load_factor)
        qf.add_alt(hashes[0])
        self.assertEqual(qf.quotient, 3)
        qf.add_alt(7 << 29)  # a new element expands it
        self.assertEqual(qf.quotient, 4)
        self.assertEqual(sorted(qf.get_hashes()), sorted(hashes + [7 << 29]))

    def test_qf_expand_past_largest_quotient(self):
        """expanding a filter with a quotient of 31 raises a clear error, from resize or add"""
        qf = QuotientFilter(quotient=3)
        qf._q = 31  # avoid allocating 2**31 slots; resize checks the quotient first
        with self.assertRaisesRegex(QuotientFilterError, "largest size"):
            qf.resize()

    def test_qf_remove_from_full_keeps_storage_type(self):
        """removing from a full filter resets the remainders without changing their storage"""
        qf = QuotientFilter(quotient=3, auto_expand=False)
        hashes = [(i << 29) | i for i in range(8)]
        for _h in hashes:
            qf.add_alt(_h)
        self.assertEqual(qf.elements_added, qf.size)
        qf.remove_alt(hashes[3])
        self.assertEqual(sorted(qf.get_hashes()), sorted(hashes[:3] + hashes[4:]))
        self.assertEqual(qf._filter.itemsize * 8, qf.bits_per_elm)
        self.assertTrue(qf.validate_metadata())

    def test_qf_len(self):
        """len() is the number of elements in the filter"""
        qf = QuotientFilter(quotient=8)
        self.assertEqual(len(qf), 0)
        for i in range(100):
            qf.add(str(i))
        qf.add("5")  # already present
        self.assertEqual(len(qf), 100)
        qf.remove("5")
        qf.remove("not added")
        self.assertEqual(len(qf), 99)
        self.assertEqual(len(qf), qf.elements_added)

    def test_qf_clear(self):
        """clear removes every element and keeps the size and settings"""
        qf = QuotientFilter(quotient=4, hash_function=fnv_1a)
        qf.max_load_factor = 0.9
        for i in range(40):
            qf.add(str(i))
        quotient = qf.quotient
        self.assertGreater(quotient, 4)  # it expanded

        qf.clear()
        self.assertEqual(len(qf), 0)
        self.assertEqual(qf.get_hashes(), [])
        self.assertFalse(any(qf.check(str(i)) for i in range(40)))
        self.assertEqual(qf.quotient, quotient)
        self.assertEqual(qf.max_load_factor, 0.9)
        self.assertTrue(qf.auto_expand)
        self.assertTrue(all(qf._is_empty_element(i) and qf._filter[i] == 0 for i in range(qf.size)))

        for i in range(10):
            qf.add(str(i))
        self.assertEqual(len(qf), 10)
        self.assertTrue(all(qf.check(str(i)) for i in range(10)))
        self.assertEqual(sorted(qf.get_hashes()), sorted(hll_hash64(str(i)) & 0xFFFFFFFF for i in range(10)))

    def test_qf_num_elements_removed(self):
        """num_elements was removed in 0.8.0; size is the number of slots"""
        qf = QuotientFilter(quotient=8)
        self.assertFalse(hasattr(qf, "num_elements"))
        self.assertEqual(256, qf.size)

    def test_quotient_filter_print_empty(self):
        """Test printing the data of a quotient filter in a manner to be read through"""
        qf = QuotientFilter(quotient=7)
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".txt", delete=DELETE_TEMP_FILES) as tmp:
            with open(tmp.name, "w") as fobj:
                qf.print(file=fobj)

            with open(tmp.name) as fobj:
                data = fobj.readlines()
        data = [x.strip() for x in data]
        self.assertEqual(data[0], "idx\t--\tO-C-S\tStatus")
        for i in range(2, len(data)):
            self.assertEqual(data[i], f"{i - 2}\t--\t0-0-0\tEmpty")

    def test_quotient_filter_print(self):
        """Test printing the data of a quotient filter in a manner to be read through not empty"""
        qf = QuotientFilter(quotient=7)
        # place entries by quotient (high bits) so the layout does not depend on the hash function
        for quotient, remainder in ((20, 1), (21, 1), (8, 1), (8, 2), (9, 3), (112, 1), (112, 2), (113, 3)):
            qf.add_alt((quotient << qf.remainder) | remainder)

        with NamedTemporaryFile(dir=os.getcwd(), suffix=".txt", delete=DELETE_TEMP_FILES) as tmp:
            with open(tmp.name, "w") as fobj:
                qf.print(file=fobj)

            with open(tmp.name) as fobj:
                data = fobj.readlines()
        data = [x.strip() for x in data]
        self.assertEqual(data[0], "idx\t--\tO-C-S\tStatus")
        self.assertEqual(data[22], "20\t--\t1-0-0\tCluster Start")
        self.assertEqual(data[23], "21\t--\t1-0-0\tCluster Start")

        self.assertEqual(data[114], "112\t--\t1-0-0\tCluster Start")
        self.assertEqual(data[115], "113\t--\t1-1-1\tContinuation")
        self.assertEqual(data[116], "114\t--\t0-0-1\tRun Start")
        self.assertEqual(data[10], "8\t--\t1-0-0\tCluster Start")
        self.assertEqual(data[11], "9\t--\t1-1-1\tContinuation")
        self.assertEqual(data[12], "10\t--\t0-0-1\tRun Start")
