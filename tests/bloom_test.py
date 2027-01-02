#!/usr/bin/env python3
"""Unittest class"""

import hashlib
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))

from probables import (  # noqa: E402
    BloomFilter,
    BloomFilterOnDisk,
    CountingBloomFilter,
    ExpandingBloomFilter,
    RotatingBloomFilter,
)
from probables.constants import UINT64_T_MAX  # noqa: E402
from probables.exceptions import InitializationError, NotSupportedError, SimilarityError  # noqa: E402
from probables.hashes import hash_with_depth_int  # noqa: E402
from tests.utilities import NamedTemporaryFile, calc_file_md5, different_hash  # noqa: E402

DELETE_TEMP_FILES = True


class TestBloomFilter(unittest.TestCase):
    """Test the default bloom filter implementation"""

    def test_bf_init(self):
        """test version information"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        self.assertEqual(blm.false_positive_rate, 0.05000000074505806)
        self.assertEqual(blm.estimated_elements, 10)
        self.assertEqual(blm.number_hashes, 4)
        self.assertEqual(blm.number_bits, 63)
        self.assertEqual(blm.elements_added, 0)
        self.assertEqual(blm.is_on_disk, False)
        self.assertEqual(blm.bloom_length, 63 // 8 + 1)

    def test_bf_ea(self):
        """test elements added is correct"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        self.assertEqual(blm.elements_added, 0)
        blm.add("this is a test")
        self.assertEqual(blm.elements_added, 1)

    def test_bf_add(self):
        """test estimate elements is correct"""
        blm = BloomFilter(est_elements=20, false_positive_rate=0.05)
        res1 = blm.estimate_elements()
        blm.add("this is a test")
        res2 = blm.estimate_elements()
        self.assertNotEqual(res1, res2)
        self.assertEqual(res1, 0)
        self.assertEqual(res2, 1)
        self.assertEqual(blm.elements_added, 1)

    def test_bf_check(self):
        """ensure that checking the bloom filter works"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        blm.add("this is another test")
        self.assertEqual(blm.check("this is a test"), True)
        self.assertEqual(blm.check("this is another test"), True)
        self.assertEqual(blm.check("this is yet another test"), False)
        self.assertEqual(blm.check("this is not another test"), False)

    def test_bf_in_check(self):
        """check that the in construct works"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        blm.add("this is another test")
        self.assertEqual("this is a test" in blm, True)
        self.assertEqual("this is another test" in blm, True)
        self.assertEqual("this is yet another test" in blm, False)
        self.assertEqual("this is not another test" in blm, False)

    def test_bf_union(self):
        """test the union of two bloom filters"""
        blm = BloomFilter(est_elements=20, false_positive_rate=0.05)
        blm.add("this is a test")
        blm.add("this is another test")
        blm2 = BloomFilter(est_elements=20, false_positive_rate=0.05)
        blm2.add("this is yet another test")

        blm3 = blm.union(blm2)
        self.assertEqual(blm3.estimate_elements(), 3)
        self.assertEqual(blm3.elements_added, 3)
        self.assertEqual(blm3.check("this is a test"), True)
        self.assertEqual(blm3.check("this is another test"), True)
        self.assertEqual(blm3.check("this is yet another test"), True)
        self.assertEqual(blm3.check("this is not another test"), False)

    def test_bf_union_diff(self):
        """make sure checking for different bloom filters works union"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        blm2 = BloomFilter(est_elements=10, false_positive_rate=0.05, hash_function=different_hash)

        self.assertRaises(SimilarityError, lambda: blm.union(blm2))

    def test_bf_intersection(self):
        """test the union of two bloom filters"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        blm.add("this is another test")
        blm2 = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm2.add("this is another test")
        blm2.add("this is yet another test")

        blm3 = blm.intersection(blm2)
        self.assertEqual(blm3.estimate_elements(), 1)
        self.assertEqual(blm3.elements_added, 1)
        self.assertEqual(blm3.check("this is a test"), False)
        self.assertEqual(blm3.check("this is another test"), True)
        self.assertEqual(blm3.check("this is yet another test"), False)
        self.assertEqual(blm3.check("this is not another test"), False)

    def test_bf_intersection_issue_57(self):
        """test the union of two bloom filters - issue 57"""
        blm = BloomFilter(est_elements=6425, false_positive_rate=0.001)
        blm.add("this is a test")
        blm.add("this is another test")
        blm2 = BloomFilter(est_elements=6425, false_positive_rate=0.001)
        blm2.add("this is another test")
        blm2.add("this is yet another test")

        blm3 = blm.intersection(blm2)
        self.assertEqual(blm3.estimate_elements(), 1)
        self.assertEqual(blm3.elements_added, 1)
        self.assertEqual(blm3.check("this is a test"), False)
        self.assertEqual(blm3.check("this is another test"), True)
        self.assertEqual(blm3.check("this is yet another test"), False)
        self.assertEqual(blm3.check("this is not another test"), False)

    def test_large_one_off_logl_compatibility(self):
        """test C version logl compatibility"""
        blm = BloomFilter(est_elements=16000000, false_positive_rate=0.0010)
        # in g++ using log instead of logl would give a different number of
        # bits and bloom length!
        self.assertEqual(28755175, blm.bloom_length)
        self.assertEqual(230041400, blm.number_bits)

    def test_bf_intersection_diff(self):
        """make sure checking for different bloom filters works intersection"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        blm2 = BloomFilter(est_elements=100, false_positive_rate=0.05)

        self.assertRaises(SimilarityError, lambda: blm.intersection(blm2))

    def test_bf_jaccard(self):
        """test the jaccard index of two bloom filters"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        blm.add("this is another test")
        blm2 = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm2.add("this is another test")
        blm2.add("this is yet another test")

        res = blm.jaccard_index(blm2)
        self.assertGreater(res, 0.50)
        self.assertLess(res, 0.75)

    def test_bf_jaccard_diff(self):
        """make sure checking for different bloom filters works jaccard"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        blm2 = BloomFilter(est_elements=100, false_positive_rate=0.05)

        self.assertRaises(SimilarityError, lambda: blm.jaccard_index(blm2))

    def test_bf_jaccard_invalid(self):
        """use an invalid type in a jaccard index"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        self.assertRaises(TypeError, lambda: blm.jaccard_index(1))  # type: ignore

    def test_bf_jaccard_invalid_msg(self):
        """check invalid type in a jaccard index message"""
        msg = "The parameter second must be of type BloomFilter or a BloomFilterOnDisk"
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        try:
            blm.jaccard_index(1)  # type: ignore
        except TypeError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_bf_union_invalid(self):
        """use an invalid type in a union"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        self.assertRaises(TypeError, lambda: blm.jaccard_index(1))  # type: ignore

    def test_bf_union_invalid_msg(self):
        """check invalid type in a union message"""
        msg = "The parameter second must be of type BloomFilter or a BloomFilterOnDisk"
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        try:
            blm.union(1)  # type: ignore
        except TypeError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_bf_intersection_invalid(self):
        """use an invalid type in a intersection"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        self.assertRaises(TypeError, lambda: blm.jaccard_index(1))  # type: ignore

    def test_bf_intersec_invalid_msg(self):
        """check invalid type in a intersection message"""
        msg = "The parameter second must be of type BloomFilter or a BloomFilterOnDisk"
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        try:
            blm.intersection(1)  # type: ignore
        except TypeError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_bf_jaccard_empty(self):
        """make sure checking for different bloom filters works jaccard"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm2 = BloomFilter(est_elements=10, false_positive_rate=0.05)

        blm3 = blm.jaccard_index(blm2)
        self.assertEqual(blm3, 1.0)

    def test_bf_stats(self):
        """test that the information in the stats is correct"""
        msg = (
            "BloomFilter:\n"
            "\tbits: 63\n"
            "\testimated elements: 10\n"
            "\tnumber hashes: 4\n"
            "\tmax false positive rate: 0.050000\n"
            "\tbloom length (8 bits): 8\n"
            "\telements added: 10\n"
            "\testimated elements added: 10\n"
            "\tcurrent false positive rate: 0.048806\n"
            "\texport size (bytes): 28\n"
            "\tnumber bits set: 31\n"
            "\tis on disk: no\n"
        )
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        for i in range(0, 10):
            tmp = f"this is a test {i}"
            blm.add(tmp)
        stats = str(blm)
        self.assertEqual(stats, msg)

    def test_bf_export_hex(self):
        """test the exporting of the bloom filter to a hex string"""
        hex_val = "6da491461a6bba4d000000000000000a000000000000000a3d4ccccd"
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        for i in range(0, 10):
            tmp = f"this is a test {i}"
            blm.add(tmp)
        hex_out = blm.export_hex()

        self.assertEqual(hex_out, hex_val)

    def test_bf_load_hex(self):
        """test importing a bloom filter from hex value"""
        hex_val = "6da491461a6bba4d000000000000000a000000000000000a3d4ccccd"
        blm = BloomFilter(hex_string=hex_val)

        self.assertEqual("this is a test 0" in blm, True)
        self.assertEqual("this is a test 1" in blm, True)
        self.assertEqual("this is a test 2" in blm, True)
        self.assertEqual("this is a test 3" in blm, True)
        self.assertEqual("this is a test 4" in blm, True)
        self.assertEqual("this is a test 5" in blm, True)
        self.assertEqual("this is a test 6" in blm, True)
        self.assertEqual("this is a test 7" in blm, True)
        self.assertEqual("this is a test 8" in blm, True)
        self.assertEqual("this is a test 9" in blm, True)

        self.assertEqual("this is a test 10" in blm, False)
        self.assertEqual("this is a test 11" in blm, False)
        # self.assertEqual("this is a test 12" in blm, False)  # This is a false positive!
        self.assertEqual("this is a test 15" in blm, False)

    def test_bf_export_c_header_user_path(self):
        """test exporting a c header to a path that starts with ~"""
        with TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home, "USERPROFILE": home}):
            blm = BloomFilter(est_elements=10, false_positive_rate=0.01)
            blm.export_c_header("~/test.h")
            self.assertTrue((Path(home) / "test.h").is_file())

    def test_bf_load_user_path(self):
        """test loading a bloom filter from a path that starts with ~"""
        with TemporaryDirectory() as home, mock.patch.dict(os.environ, {"HOME": home, "USERPROFILE": home}):
            blm = BloomFilter(est_elements=10, false_positive_rate=0.01)
            blm.add("this is a test")
            blm.export("~/test.blm")

            blm2 = BloomFilter(filepath="~/test.blm")
            self.assertTrue(blm2.check("this is a test"))

    def test_bf_export_c_header(self):
        """test exporting a c header"""

        hex_val = "6da491461a6bba4d000000000000000a000000000000000a3d4ccccd"
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        for i in range(0, 10):
            tmp = f"this is a test {i}"
            blm.add(tmp)
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm.export_c_header(fobj.name)

            # now load the file, parse it and do some tests!
            with open(fobj.name) as fobj:
                data = fobj.readlines()
        data = [x.strip() for x in data]

        self.assertEqual("/* BloomFilter Export of a standard BloomFilter */", data[0])
        self.assertEqual("#include <inttypes.h>", data[1])
        self.assertEqual(f"const uint64_t estimated_elements = {blm.estimated_elements};", data[2])
        self.assertEqual(f"const uint64_t elements_added = {blm.elements_added};", data[3])
        self.assertEqual(f"const float false_positive_rate = {blm.false_positive_rate};", data[4])
        self.assertEqual(f"const uint64_t number_bits = {blm.number_bits};", data[5])
        self.assertEqual(f"const unsigned int number_hashes = {blm.number_hashes};", data[6])
        self.assertEqual("const unsigned char bloom[] = {", data[7])
        self.assertEqual("};", data[-1])

        # rebuild the hex version!
        new_hex = "".join([x.strip().replace("0x", "") for x in " ".join(data[8:-1]).split(",")])
        self.assertEqual(hex_val, new_hex)

    def test_bf_load_invalid_hex(self):
        """test importing a bloom filter from an invalid hex value"""
        hex_val = "85f240623b6d9459000000000000000a000000000000000a3d4ccccQ"
        self.assertRaises(InitializationError, lambda: BloomFilter(hex_string=hex_val))

    def test_bf_export_file(self):
        """test exporting bloom filter to file"""
        md5_val = "8d27e30e1c5875b0edcf7413c7bdb221"
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")

        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
        self.assertEqual(md5_out, md5_val)

    def test_bf_bytes(self):
        """test exporting BloomFilter to bytes"""
        md5_val = "8d27e30e1c5875b0edcf7413c7bdb221"
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        b = bytes(blm)
        md5_out = hashlib.md5(b).hexdigest()
        self.assertEqual(md5_out, md5_val)

    def test_bf_frombytes_subclass(self):
        """frombytes on a subclass returns the subclass"""

        class MyBloom(BloomFilter):
            pass

        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        blm2 = MyBloom.frombytes(bytes(blm))
        self.assertIs(type(blm2), MyBloom)
        self.assertTrue(blm2.check("this is a test"))

    def test_bf_frombytes(self):
        """test loading BloomFilter from bytes"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        bytes_out = bytes(blm)

        blm2 = BloomFilter.frombytes(bytes_out)

        self.assertEqual(blm2.false_positive_rate, 0.05000000074505806)
        self.assertEqual(blm2.estimated_elements, 10)
        self.assertEqual(blm2.number_hashes, 4)
        self.assertEqual(blm2.number_bits, 63)
        self.assertEqual(blm2.elements_added, 1)
        self.assertEqual(blm2.is_on_disk, False)
        self.assertEqual(blm2.bloom_length, 63 // 8 + 1)

    def test_bf_load_file(self):
        """test loading bloom filter from file"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")

        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm.export(fobj.name)
            blm2 = BloomFilter(filepath=fobj.name)

        self.assertEqual("this is a test" in blm2, True)
        self.assertEqual("this is not a test" in blm2, False)

    def test_bf_full_union_exports(self):
        """the union of full filters can be exported (elements_added was -1, which the footer cannot hold)"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.5)
        for i in range(200):
            blm.add(str(i))
        union = blm.union(blm)
        self.assertEqual(union.elements_added, UINT64_T_MAX)
        self.assertEqual(BloomFilter.frombytes(bytes(union)).elements_added, UINT64_T_MAX)

    def test_bf_all_bits_set(self):
        """test inserting too many elements so that the all bits are set"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        for i in range(100):
            blm.add(str(i))
        # every bit set: too many elements to estimate, UINT64_T_MAX as in the C library (was -1)
        self.assertEqual(UINT64_T_MAX, blm.estimate_elements())

    def test_bf_load_invalid_file(self):
        """test importing a bloom filter from an invalid filepath"""
        filename = "invalid.blm"
        self.assertRaises(InitializationError, lambda: BloomFilter(filepath=filename))

    def test_bf_invalid_params_msg(self):
        """test importing a bloom filter from an invalid filepath msg"""
        filename = "invalid.blm"
        msg = "Bloom Filter: failed to load provided file"
        try:
            BloomFilter(filepath=filename)
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_invalid_fpr(self):
        """test if invalid false positive rate provided"""

        def runner():
            """runner"""
            BloomFilter(est_elements=100, false_positive_rate=1.1)

        self.assertRaises(InitializationError, runner)
        try:
            runner()
        except InitializationError as ex:
            msg = "Bloom: false positive rate must be between 0.0 and 1.0"
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_invalid_estimated_els(self):
        """test if invalid estimated elements provided"""

        def runner():
            """runner"""
            BloomFilter(est_elements=0, false_positive_rate=0.1)

        self.assertRaises(InitializationError, runner)
        try:
            runner()
        except InitializationError as ex:
            msg = "Bloom: estimated elements must be an integer greater than 0"
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_invalid_fpr_2(self):
        """test if invalid false positive rate provided is non numeric"""

        def runner():
            """runner"""
            BloomFilter(est_elements=100, false_positive_rate="1.1")  # type: ignore

        self.assertRaises(InitializationError, runner)
        try:
            runner()
        except InitializationError as ex:
            msg = "Bloom: false positive rate must be between 0.0 and 1.0"
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_estimated_els_must_be_an_integer(self):
        """floats and bools are rejected (10.5 built a filter whose export failed); numpy-style ints work"""
        for est in (10.5, 10.0, True):
            with self.subTest(est=est):
                self.assertRaises(InitializationError, BloomFilter, est_elements=est, false_positive_rate=0.1)
                self.assertRaises(InitializationError, CountingBloomFilter, est_elements=est, false_positive_rate=0.1)

        class IndexInt:  # behaves like a numpy integer
            def __index__(self):
                return 10

        self.assertEqual(BloomFilter(est_elements=IndexInt(), false_positive_rate=0.1).estimated_elements, 10)

    def test_expanding_needs_both_params(self):
        """Expanding and Rotating Bloom Filters need both sizing parameters (est_elements defaulted to 100)"""
        for cls in (ExpandingBloomFilter, RotatingBloomFilter):
            with self.subTest(cls=cls.__name__):
                self.assertRaises(InitializationError, cls, false_positive_rate=0.01)
                self.assertRaises(InitializationError, cls, est_elements=10)
                self.assertRaises(InitializationError, cls)

    def test_invalid_estimated_els_2(self):
        """test if invalid estimated elements provided is non numeric"""

        def runner():
            """runner"""
            BloomFilter(est_elements=[0], false_positive_rate=0.1)  # type: ignore

        self.assertRaises(InitializationError, runner)
        try:
            runner()
        except InitializationError as ex:
            msg = "Bloom: estimated elements must be an integer greater than 0"
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_invalid_number_hashes(self):
        """test if invalid estimated elements provided"""

        def runner():
            """runner"""
            BloomFilter(est_elements=10, false_positive_rate=0.999)

        self.assertRaises(InitializationError, runner)
        try:
            runner()
        except InitializationError as ex:
            msg = "Bloom: Number hashes is zero; unusable parameters provided"
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_bf_clear(self):
        """test clearing out the bloom filter"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        self.assertEqual(blm.elements_added, 0)
        for i in range(0, 10):
            tmp = f"this is a test {i}"
            blm.add(tmp)
        self.assertEqual(blm.elements_added, 10)

        blm.clear()
        self.assertEqual(blm.elements_added, 0)
        for idx in range(blm.bloom_length):
            self.assertEqual(blm._get_element(idx), 0)

    def test_bf_use_different_hash(self):
        """test that the different hash works as intended"""
        md5_val = "7f590086f9b962387e145899dd001256"  # for default hash used
        results = [
            14409285476674975580,
            6203976290780191624,
            5074829385518853901,
            3953072760750514173,
            11782747630324011555,
        ]

        @hash_with_depth_int
        def my_hash(key, depth=1, encoding="utf-8"):
            """my hash function"""
            max64mod = UINT64_T_MAX + 1
            val = int(hashlib.sha512(key.encode(encoding)).hexdigest(), 16)
            return val % max64mod

        blm = BloomFilter(est_elements=10, false_positive_rate=0.05, hash_function=my_hash)
        self.assertEqual(blm.elements_added, 0)
        blm.add("this is a test")
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm.export(fobj.name)

            md5_out = calc_file_md5(fobj.name)
        self.assertNotEqual(md5_out, md5_val)

        for i in range(0, 10):
            tmp = f"this is a test {i}"
            blm.add(tmp)

        self.assertEqual(blm.elements_added, 11)

        for i in range(0, 10):
            tmp = f"this is a test {i}"
            self.assertTrue(blm.check(tmp))

        self.assertEqual(blm.hashes("this is a test", 5), results)
        res = blm.hashes("this is a test", 1)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0], results[0])

    def test_another_hashing_algo(self):
        """test defining a completely different hashing strategy"""
        md5_val = "7f590086f9b962387e145899dd001256"  # for default hash used
        results = [
            14409285476674975580,
            1383622036369840193,
            10825905054403519891,
            3456253732347153957,
            1494124715262089992,
        ]

        def my_hash(key, depth, encoding="utf-8"):
            """my hashing strategy"""
            max64mod = UINT64_T_MAX + 1
            results = list()
            for i in range(0, depth):
                tmp = key[i:] + key[:i]
                val = int(hashlib.sha512(tmp.encode(encoding)).hexdigest(), 16)
                results.append(val % max64mod)
            return results

        blm = BloomFilter(est_elements=10, false_positive_rate=0.05, hash_function=my_hash)

        self.assertEqual(blm.elements_added, 0)
        blm.add("this is a test")
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
        self.assertNotEqual(md5_out, md5_val)

        for i in range(0, 10):
            tmp = f"this is a test {i}"
            blm.add(tmp)

        self.assertEqual(blm.elements_added, 11)

        for i in range(0, 10):
            tmp = f"this is a test {i}"
            self.assertTrue(blm.check(tmp))

        self.assertEqual(blm.hashes("this is a test", 5), results)
        res = blm.hashes("this is a test", 1)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0], results[0])


class TestBloomFilterOnDisk(unittest.TestCase):
    """Test the Bloom Filter on disk implementation"""

    def test_bfod_export_own_file_relative(self):
        """test exporting to the filter's own file given as a relative path"""
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)

        blm = BloomFilterOnDisk("own.blm", est_elements=10, false_positive_rate=0.05)
        self.addCleanup(blm.close)
        blm.add("this is a test")
        blm.export("own.blm")
        blm.export(Path("./own.blm"))
        blm.close()

        self.assertEqual(os.listdir(tmp.name), ["own.blm"])
        reopened = BloomFilterOnDisk("own.blm")
        self.addCleanup(reopened.close)
        self.assertTrue(reopened.check("this is a test"))

    def test_bfod_export_expands_user(self):
        """test exporting to a path in the home directory"""
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)

        blm = BloomFilterOnDisk(home / "own.blm", est_elements=10, false_positive_rate=0.05)
        self.addCleanup(blm.close)
        blm.add("this is a test")
        with mock.patch.dict(os.environ, {"HOME": tmp.name, "USERPROFILE": tmp.name}):
            blm.export("~/copy.blm")

        copy = BloomFilterOnDisk(home / "copy.blm")
        self.addCleanup(copy.close)
        self.assertTrue(copy.check("this is a test"))

    def test_bfod_failed_init_closes_quietly(self):
        """an object whose __init__ failed is cleaned up without an ignored AttributeError in __del__"""
        import gc

        reported = []
        old_hook = sys.unraisablehook
        sys.unraisablehook = reported.append
        try:
            self.assertRaises(TypeError, lambda: BloomFilterOnDisk())  # type: ignore[call-arg]
            gc.collect()
        finally:
            sys.unraisablehook = old_hook
        self.assertEqual(reported, [])

    def test_bfod_init(self):
        """test the initalization of the on disk version"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 10, 0.05) as blmd,
        ):
            self.assertEqual(blmd.false_positive_rate, 0.05000000074505806)
            self.assertEqual(blmd.estimated_elements, 10)
            self.assertEqual(blmd.number_hashes, 4)
            self.assertEqual(blmd.number_bits, 63)
            self.assertEqual(blmd.elements_added, 0)
            self.assertEqual(blmd.is_on_disk, True)
            self.assertEqual(blmd.bloom_length, 63 // 8 + 1)

    def test_bfod_ea(self):
        """test on disk elements added is correct"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 10, 0.05) as blmd,
        ):
            self.assertEqual(blmd.elements_added, 0)
            blmd.add("this is a test")
            self.assertEqual(blmd.elements_added, 1)

    def test_bfod_ee(self):
        """test on disk estimate elements is correct on disk"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 20, 0.05) as blmd,
        ):
            res1 = blmd.estimate_elements()
            blmd.add("this is a test")
            res2 = blmd.estimate_elements()
            self.assertNotEqual(res1, res2)
            self.assertEqual(res1, 0)
            self.assertEqual(res2, 1)

    def test_bfod_check(self):
        """ensure the use of check works on disk bloom"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 10, 0.05) as blm,
        ):
            blm.add("this is a test")
            blm.add("this is another test")
            self.assertEqual(blm.check("this is a test"), True)
            self.assertEqual(blm.check("this is another test"), True)
            self.assertEqual(blm.check("this is yet another test"), False)
            self.assertEqual(blm.check("this is not another test"), False)

    def test_bfod_union(self):
        """test the union of two bloom filters on disk"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 20, 0.05) as blm,
        ):
            blm.add("this is a test")
            blm.add("this is another test")
            blm2 = BloomFilter(20, 0.05)
            blm2.add("this is yet another test")

            blm3 = blm.union(blm2)
            self.assertEqual(blm3.estimate_elements(), 3)
            self.assertEqual(blm3.elements_added, 3)
            self.assertEqual(blm3.check("this is a test"), True)
            self.assertEqual(blm3.check("this is another test"), True)
            self.assertEqual(blm3.check("this is yet another test"), True)
            self.assertEqual(blm3.check("this is not another test"), False)

    def test_bfod_intersection(self):
        """test the intersection of two bloom filters on disk"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 10, 0.05) as blm,
        ):
            blm.add("this is a test")
            blm.add("this is another test")
            blm2 = BloomFilter(10, 0.05)
            blm2.add("this is another test")
            blm2.add("this is yet another test")

            blm3 = blm.intersection(blm2)
            self.assertEqual(blm3.estimate_elements(), 1)
            self.assertEqual(blm3.elements_added, 1)
            self.assertEqual(blm3.check("this is a test"), False)
            self.assertEqual(blm3.check("this is another test"), True)
            self.assertEqual(blm3.check("this is yet another test"), False)
            self.assertEqual(blm3.check("this is not another test"), False)

    def test_bfod_jaccard(self):
        """test the on disk jaccard index of two bloom filters"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 20, 0.05) as blm,
        ):
            blm.add("this is a test")
            blm.add("this is another test")
            blm2 = BloomFilter(20, 0.05)
            blm2.add("this is another test")
            blm2.add("this is yet another test")

            res = blm.jaccard_index(blm2)
            self.assertGreater(res, 0.33)
            self.assertLess(res, 0.50)

    def test_bfod_load_on_disk(self):
        """test loading a previously saved blm on disk"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm = BloomFilter(10, 0.05)
            blm.add("this is a test")
            blm.export(fobj.name)

            blmd = BloomFilterOnDisk(fobj.name)
            self.assertEqual("this is a test" in blmd, True)
            self.assertEqual("this is not a test" in blmd, False)
            blmd.close()

    def test_bfod_load_invalid_file(self):
        """test importing a bloom filter on disk from an invalid filepath"""
        filename = "invalid.blm"
        self.assertRaises(InitializationError, lambda: BloomFilterOnDisk(filepath=filename))

    def test_bfod_invalid_params_msg(self):
        """test importing a bloom filter on disk from an invalid filepath msg"""
        filename = "invalid.blm"
        msg = "Insufficient parameters to set up the On Disk Bloom Filter"
        try:
            BloomFilterOnDisk(filepath=filename)
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_bfod_close_del(self):
        """close an on disk bloom using the del syntax"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm = BloomFilterOnDisk(fobj.name, 10, 0.05)
            blm.add("this is a test")
            del blm
            try:
                self.assertEqual(True, blm)  # type: ignore # noqa: F821
            except UnboundLocalError as ex:
                msg1 = "local variable 'blm' referenced before assignment"
                msg2 = "cannot access local variable 'blm' where it is not associated with a value"
                self.assertIn(str(ex), [msg1, msg2])
            else:
                self.assertEqual(True, False)
            # test that it was closed and saved
            self.assertTrue(os.path.exists(fobj.name))
            blm_new = BloomFilterOnDisk(fobj.name)
            self.assertTrue("this is a test" in blm_new)
            self.assertFalse("test test test" in blm_new)
            blm_new.close()

    def test_bfod_with_statement(self):
        """a `with` block closes the filter at its end, writing it to disk, even after an exception"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            with BloomFilterOnDisk(fobj.name, 10, 0.05) as blm:
                self.assertIsInstance(blm, BloomFilterOnDisk)
                blm.add("this is a test")
            self.assertIsNone(blm._BloomFilterOnDisk__file_pointer)  # type: ignore
            with BloomFilterOnDisk(fobj.name) as reopened:
                self.assertTrue("this is a test" in reopened)
                self.assertEqual(reopened.elements_added, 1)

            with self.assertRaises(ValueError), BloomFilterOnDisk(fobj.name) as blm:
                blm.add("added before the error")
                raise ValueError("an error inside the block")
            self.assertIsNone(blm._BloomFilterOnDisk__file_pointer)  # type: ignore
            with BloomFilterOnDisk(fobj.name) as reopened:
                self.assertTrue("added before the error" in reopened)

    # export to new file
    def test_bfod_export(self):
        """export to on disk to new file"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:  # noqa: SIM117
            with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj1:
                blm = BloomFilterOnDisk(fobj.name, 10, 0.05)
                blm.add("this is a test")

                blm.export(fobj1.name)
                blm.close()

                md5_1 = calc_file_md5(fobj.name)
                md5_2 = calc_file_md5(fobj1.name)
                self.assertEqual(md5_1, md5_2)

    def test_bfod_bytes(self):
        """test exporting an on disk Bloom Filter to bytes"""
        md5_val = "8d27e30e1c5875b0edcf7413c7bdb221"
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 10, 0.05) as blm,
        ):
            blm.add("this is a test")
            b = bytes(blm)
            md5_out = hashlib.md5(b).hexdigest()
            self.assertEqual(md5_out, md5_val)

    def test_bfod_reopen_keeps_data(self):
        """reopening with est_elements and false_positive_rate loads the file (it erased it)"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm = BloomFilterOnDisk(fobj.name, est_elements=1000, false_positive_rate=0.01)
            blm.add("hello")
            blm.close()
            blm2 = BloomFilterOnDisk(fobj.name, est_elements=1000, false_positive_rate=0.01)
            self.assertTrue(blm2.check("hello"))
            self.assertEqual(blm2.elements_added, 1)
            blm2.close()

    def test_bfod_frombytes(self):
        """test loading an on disk BloomFilter from bytes (raises exception)"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 10, 0.05) as blm,
        ):
            blm.add("this is a test")
            bytes_out = bytes(blm)
        self.assertRaises(NotSupportedError, lambda: BloomFilterOnDisk.frombytes(bytes_out))

    def test_bfod_frombytes_msg(self):
        """test loading an on disk BloomFilter from bytes (message)"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 10, 0.05) as blm,
        ):
            blm.add("this is a test")
            bytes_out = bytes(blm)
        try:
            BloomFilterOnDisk.frombytes(bytes_out)
        except NotSupportedError as ex:
            msg = "Loading from bytes is currently not supported by the on disk Bloom Filter"
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_bfod_export_hex(self):
        """test that page error is thrown correctly"""
        hex_val = "6da491461a6bba4d000000000000000a000000000000000a3d4ccccd"
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            for i in range(0, 10):
                tmp = f"this is a test {i}"
                blm.add(tmp)
            hex_out = blm.export_hex()
            self.assertEqual(hex_out, hex_val)

    def test_bfod_no_hex_string(self):
        """the on disk Bloom Filter has no hex_string parameter (it only ever raised NotSupportedError)"""
        hex_val = "85f240623b6d9459000000000000000a000000000000000a3d4ccccd"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            self.assertRaises(TypeError, lambda: BloomFilterOnDisk(filepath=fobj.name, hex_string=hex_val))

    def test_bfod_export_c_header(self):
        """test exporting a c header"""
        hex_val = "6da491461a6bba4d000000000000000a000000000000000a3d4ccccd"
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            for i in range(0, 10):
                tmp = f"this is a test {i}"
                blm.add(tmp)
            with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
                blm.export_c_header(fobj.name)

                # now load the file, parse it and do some tests!
                with open(fobj.name) as fobj:
                    data = fobj.readlines()

        data = [x.strip() for x in data]

        self.assertEqual("/* BloomFilter Export of a standard BloomFilter */", data[0])
        self.assertEqual("#include <inttypes.h>", data[1])
        self.assertEqual(f"const uint64_t estimated_elements = {blm.estimated_elements};", data[2])
        self.assertEqual(f"const uint64_t elements_added = {blm.elements_added};", data[3])
        self.assertEqual(f"const float false_positive_rate = {blm.false_positive_rate};", data[4])
        self.assertEqual(f"const uint64_t number_bits = {blm.number_bits};", data[5])
        self.assertEqual(f"const unsigned int number_hashes = {blm.number_hashes};", data[6])
        self.assertEqual("const unsigned char bloom[] = {", data[7])
        self.assertEqual("};", data[-1])

        # rebuild the hex version!
        new_hex = "".join([x.strip().replace("0x", "") for x in " ".join(data[8:-1]).split(",")])
        self.assertEqual(hex_val, new_hex)

    def test_bfod_clear(self):
        """test clearing out the bloom filter on disk"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(filepath=fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            self.assertEqual(blm.elements_added, 0)
            for i in range(0, 10):
                tmp = f"this is a test {i}"
                blm.add(tmp)
            self.assertEqual(blm.elements_added, 10)

            blm.clear()
            self.assertEqual(blm.elements_added, 0)
            for idx in range(blm.bloom_length):
                self.assertEqual(blm._get_element(idx), 0)

    def test_bfod_union_diff(self):
        """make sure checking for different bloom filters on disk works union"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            blm.add("this is a test")
            blm2 = BloomFilter(est_elements=10, false_positive_rate=0.05, hash_function=different_hash)

            self.assertRaises(SimilarityError, lambda: blm.union(blm2))

    def test_bfod_intersection_diff(self):
        """make sure checking for different bloom filters on disk works intersection"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            blm.add("this is a test")
            blm2 = BloomFilter(est_elements=10, false_positive_rate=0.05, hash_function=different_hash)

            self.assertRaises(SimilarityError, lambda: blm.intersection(blm2))

    def test_bfod_jaccard_diff(self):
        """make sure checking for different bloom filters on disk works jaccard"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            blm.add("this is a test")
            blm2 = BloomFilter(est_elements=10, false_positive_rate=0.05, hash_function=different_hash)

            self.assertRaises(SimilarityError, lambda: blm.jaccard_index(blm2))

    def test_bfod_jaccard_invalid(self):
        """use an invalid type in a jaccard index cbf"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            blm.add("this is a test")
            self.assertRaises(TypeError, lambda: blm.jaccard_index(1))  # type: ignore

    def test_bfod_jaccard_invalid_msg(self):
        """check invalid type in a jaccard index message cbf"""
        msg = "The parameter second must be of type BloomFilter or a BloomFilterOnDisk"
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            blm.add("this is a test")
            try:
                blm.jaccard_index(1)  # type: ignore
            except TypeError as ex:
                self.assertEqual(str(ex), msg)
            else:
                self.assertEqual(True, False)

    def test_bfod_union_invalid(self):
        """use an invalid type in a union cbf"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            blm.add("this is a test")
            self.assertRaises(TypeError, lambda: blm.jaccard_index(1))  # type: ignore

    def test_bfod_union_invalid_msg(self):
        """check invalid type in a union message cbf"""
        msg = "The parameter second must be of type BloomFilter or a BloomFilterOnDisk"
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            blm.add("this is a test")
            try:
                blm.union(1)  # type: ignore
            except TypeError as ex:
                self.assertEqual(str(ex), msg)
            else:
                self.assertEqual(True, False)

    def test_bfod_intersection_invalid(self):
        """use an invalid type in a intersection cbf"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            blm.add("this is a test")
            self.assertRaises(TypeError, lambda: blm.jaccard_index(1))  # type: ignore

    def test_cbf_intersec_invalid_msg(self):
        """check invalid type in a intersection message cbf"""
        msg = "The parameter second must be of type BloomFilter or a BloomFilterOnDisk"
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            blm.add("this is a test")
            try:
                blm.intersection(1)  # type: ignore
            except TypeError as ex:
                self.assertEqual(str(ex), msg)

    def test_bfod_all_bits_set(self):
        """test inserting too many elements so that the all bits are set"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            for i in range(100):
                blm.add(str(i))
            # every bit set: too many elements to estimate, UINT64_T_MAX as in the C library (was -1)
            self.assertEqual(UINT64_T_MAX, blm.estimate_elements())


class TestBloomFilterReviewFixes(unittest.TestCase):
    """Regression tests for issues found in code review"""

    @staticmethod
    def _footer_elements_added(path: str) -> int:
        """the elements added stored in an exported Bloom Filter file"""
        with open(path, "rb") as filepointer:
            data = filepointer.read()
        return BloomFilter._FOOTER_STRUCT.unpack(data[-BloomFilter._FOOTER_STRUCT.size :])[1]

    def test_on_disk_reopen_keeps_elements_added(self):
        """reopening an on disk Bloom Filter keeps its elements added (it was reset to 0)"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm = BloomFilterOnDisk(fobj.name, 10, 0.05)
            for i in range(5):
                blm.add(str(i))
            blm.close()
            reopened = BloomFilterOnDisk(fobj.name)
            self.assertEqual(5, reopened.elements_added)
            reopened.add("one more")
            reopened.close()
            self.assertEqual(6, self._footer_elements_added(fobj.name))  # it was written as 1

    def test_on_disk_footer_current_without_close(self):
        """each add updates the count in the file, without closing or exporting"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 100, 0.05) as blm,
        ):
            for i in range(7):
                blm.add(str(i))
            self.assertEqual(7, self._footer_elements_added(fobj.name))
            blm.clear()
            self.assertEqual(0, self._footer_elements_added(fobj.name))
            self.assertEqual(0, blm._cnt_number_bits_set())

    def test_zero_false_positive_rate(self):
        """a false positive rate of 0, or too small for a 32-bit float, raises InitializationError"""
        for rate in (0.0, 1e-50):
            self.assertRaises(InitializationError, BloomFilter, 10, rate)
        # the expanding filter's default rate is 0.0; it raised a bare ValueError
        self.assertRaises(InitializationError, ExpandingBloomFilter, est_elements=10)

    def test_bit_operations_match_bytewise(self):
        """bit counts, union, intersection, and jaccard index match a byte-by-byte calculation"""
        first, second = BloomFilter(500, 0.01), BloomFilter(500, 0.01)
        for i in range(400):
            first.add(f"a{i}")
            second.add(f"b{i % 250}")
            second.add(f"a{i % 100}")
        pairs = list(zip(first.bloom, second.bloom, strict=True))
        self.assertEqual(sum(bin(x).count("1") for x in first.bloom), first._cnt_number_bits_set())
        self.assertEqual([x | y for x, y in pairs], list(first.union(second).bloom))
        self.assertEqual([x & y for x, y in pairs], list(first.intersection(second).bloom))
        union = sum(bin(x | y).count("1") for x, y in pairs)
        intersection = sum(bin(x & y).count("1") for x, y in pairs)
        self.assertEqual(intersection / union, first.jaccard_index(second))
        empty = BloomFilter(500, 0.01)
        self.assertEqual(1.0, empty.jaccard_index(BloomFilter(500, 0.01)))

    def test_on_disk_bit_operations(self):
        """an on disk Bloom Filter gives the same results as one in memory"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, 500, 0.01) as on_disk,
        ):
            in_memory, other = BloomFilter(500, 0.01), BloomFilter(500, 0.01)
            for i in range(300):
                on_disk.add(str(i))
                in_memory.add(str(i))
                other.add(str(i * 3))
            self.assertEqual(in_memory._cnt_number_bits_set(), on_disk._cnt_number_bits_set())
            self.assertEqual(bytes(in_memory.union(other)), bytes(on_disk.union(other)))
            self.assertEqual(bytes(in_memory.intersection(other)), bytes(on_disk.intersection(other)))
            self.assertEqual(in_memory.jaccard_index(other), on_disk.jaccard_index(other))

    def test_clear_in_place(self):
        """clear() empties the same bit array"""
        blm = BloomFilter(100, 0.05)
        bits = blm.bloom
        for i in range(50):
            blm.add(str(i))
        blm.clear()
        self.assertIs(bits, blm.bloom)
        self.assertEqual(0, blm._cnt_number_bits_set())
        self.assertEqual(0, blm.elements_added)

    def test_rejects_counting_bloom_filter(self):
        """union, intersection, and jaccard_index reject CountingBloomFilter"""
        msg = "The parameter second must be of type BloomFilter or a BloomFilterOnDisk"
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        cbf = CountingBloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("a")
        cbf.add("a")
        for method in (blm.union, blm.intersection, blm.jaccard_index):
            with self.assertRaises(TypeError) as ctx:
                method(cbf)  # type: ignore
            self.assertEqual(str(ctx.exception), msg)

        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as on_disk,
        ):
            on_disk.add("a")
            for method in (on_disk.union, on_disk.intersection, on_disk.jaccard_index):
                with self.assertRaises(TypeError) as ctx:
                    method(cbf)  # type: ignore
                self.assertEqual(str(ctx.exception), msg)


class TestElementsAddedSetter(unittest.TestCase):
    def test_elements_added_setter_is_guarded(self):
        """setting elements_added still works, but values the export cannot store raise (they broke export)"""
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.elements_added = 5
        self.assertEqual(blm.elements_added, 5)
        for bad in (-5, UINT64_T_MAX + 1, 1.5, "3", True, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                blm.elements_added = bad  # type: ignore[assignment]
        self.assertEqual(blm.elements_added, 5)
        self.assertEqual(BloomFilter.frombytes(bytes(blm)).elements_added, 5)

    def test_on_disk_setter_writes_the_file(self):
        """on disk, setting elements_added updates bytes() and the file, as add does (bytes() kept the old value)"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            with BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm:
                blm.add("this is a test")
                blm.elements_added = 7
                self.assertEqual(7, BloomFilter.frombytes(bytes(blm)).elements_added)
                with self.assertRaises(ValueError):
                    blm.elements_added = -1
                self.assertEqual(7, blm.elements_added)
            self.assertEqual(7, BloomFilter(filepath=fobj.name).elements_added)


class TestBloomFilterOnDiskExport(unittest.TestCase):
    def test_bfod_export_file_object(self):
        """export writes to an open file, like the other filters (it raised TypeError)"""
        from io import BytesIO

        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            blm = BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05)
            blm.add("this is a test")
            out = BytesIO()
            blm.export(out)
            blm.close()
            with open(fobj.name, "rb") as saved:
                self.assertEqual(out.getvalue(), saved.read())
        self.assertTrue(BloomFilter.frombytes(out.getvalue()).check("this is a test"))

    def test_bfod_export_none(self):
        """export(None) raises instead of silently doing nothing"""
        with (
            NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj,
            BloomFilterOnDisk(fobj.name, est_elements=10, false_positive_rate=0.05) as blm,
        ):
            self.assertRaises(TypeError, blm.export, None)


class TestBloomFilterLoadValidation(unittest.TestCase):
    """Loading checks that the data is exactly the array its footer describes plus the footer"""

    def _data(self):
        blm = BloomFilter(est_elements=10, false_positive_rate=0.05)
        blm.add("this is a test")
        return bytes(blm)

    def test_bf_frombytes_wrong_size(self):
        """truncated, padded, or footer-only data raises InitializationError (truncated data loaded before)"""
        data = self._data()
        for bad in (data[10:], data + b"\x00", data[-20:], b"", b"\x01" * 7):
            with self.subTest(size=len(bad)):
                self.assertRaises(InitializationError, BloomFilter.frombytes, bad)

    def test_bf_load_hex_invalid(self):
        """a truncated, odd-length, or non-hex string raises InitializationError"""
        hex_string = BloomFilter(est_elements=10, false_positive_rate=0.05).export_hex()
        for bad in (hex_string[4:], hex_string[1:], "zz" + hex_string[2:]):
            with self.subTest(bad=bad[:8]):
                self.assertRaises(InitializationError, BloomFilter, hex_string=bad)

    def test_bf_invalid_hex_string_not_ignored(self):
        """a hex_string that is not hex raises, instead of silently building an empty filter"""
        for cls in (BloomFilter, CountingBloomFilter):
            with self.subTest(cls=cls.__name__):
                self.assertRaises(
                    InitializationError, cls, est_elements=10, false_positive_rate=0.05, hex_string="not hex!"
                )

    def test_bf_load_file_truncated(self):
        """a truncated file raises InitializationError"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            Path(fobj.name).write_bytes(self._data()[5:])
            self.assertRaises(InitializationError, BloomFilter, filepath=fobj.name)

    def test_bfod_load_file_truncated(self):
        """a truncated file opened on disk raises InitializationError"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".blm", delete=DELETE_TEMP_FILES) as fobj:
            Path(fobj.name).write_bytes(self._data()[5:])
            self.assertRaises(InitializationError, BloomFilterOnDisk, fobj.name)


if __name__ == "__main__":
    unittest.main()
