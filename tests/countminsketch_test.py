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

from probables import CountMeanMinSketch, CountMeanSketch, CountMinSketch, HeavyHitters, StreamThreshold  # noqa: E402
from probables.constants import INT32_T_MAX, INT32_T_MIN, INT64_T_MAX, INT64_T_MIN  # noqa: E402
from probables.exceptions import CountMinSketchError, InitializationError, NotSupportedError  # noqa: E402
from tests.utilities import NamedTemporaryFile, calc_file_md5, different_hash  # noqa: E402

DELETE_TEMP_FILES = True


class TestCountMinSketch(unittest.TestCase):
    """Test the default count-min sketch implementation"""

    def test_cms_init_wd(self):
        """Test count-min sketch initialization using depth and width"""
        cms = CountMinSketch(width=1000, depth=5)
        self.assertEqual(cms.width, 1000)
        self.assertEqual(cms.depth, 5)
        self.assertEqual(cms.confidence, 0.96875)
        self.assertEqual(cms.error_rate, 0.002)
        self.assertEqual(cms.elements_added, 0)

    def test_cms_init_ce(self):
        """Test count-min sketch initialization using confidence and error
        rate"""
        cms = CountMinSketch(confidence=0.96875, error_rate=0.002)
        self.assertEqual(cms.width, 1000)
        self.assertEqual(cms.depth, 5)
        self.assertEqual(cms.confidence, 0.96875)
        self.assertEqual(cms.error_rate, 0.002)
        self.assertEqual(cms.elements_added, 0)

    def test_cms_init_error(self):
        """Test count-min sketch initialization without enough params"""
        self.assertRaises(InitializationError, lambda: CountMinSketch(width=1000))

    def test_cms_init_error_msg(self):
        """Test count-min sketch initialization without enough params"""
        try:
            CountMinSketch(width=1000)
        except InitializationError as ex:
            msg = (
                "Must provide one of the following to initialize the "
                "Count-Min Sketch:\n"
                "    A file to load,\n"
                "    The width and depth,\n"
                "    OR confidence and error rate"
            )
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_cms_set_query_type(self):
        """test setting different query types"""
        cms = CountMinSketch(width=1000, depth=5)
        self.assertEqual(cms.query_type, "min")
        cms.query_type = "mean-min"
        self.assertEqual(cms.query_type, "mean-min")
        cms.query_type = "mean"
        self.assertEqual(cms.query_type, "mean")
        cms.query_type = "MIN"
        self.assertEqual(cms.query_type, "min")
        for bad in ("unknown", "mena", 5):
            with self.subTest(bad=bad), self.assertRaises(ValueError):  # it fell back to 'min', hiding typos
                cms.query_type = bad  # type: ignore[assignment]
        self.assertEqual(cms.query_type, "min")

    def test_cms_add_single(self):
        """test the insertion of a single element at a time"""
        cms = CountMinSketch(width=1000, depth=5)
        self.assertEqual(cms.add("this is a test"), 1)
        self.assertEqual(cms.add("this is a test"), 2)
        self.assertEqual(cms.add("this is a test"), 3)
        self.assertEqual(cms.add("this is a test"), 4)
        self.assertEqual(cms.elements_added, 4)

    def test_cms_add_mult(self):
        """test the insertion of multiple elements at a time"""
        cms = CountMinSketch(width=1000, depth=5)
        self.assertEqual(cms.add("this is a test", 4), 4)
        self.assertEqual(cms.add("this is a test", 4), 8)
        self.assertEqual(cms.add("this is a test", 4), 12)
        self.assertEqual(cms.add("this is a test", 4), 16)
        self.assertEqual(cms.elements_added, 16)

    def test_cms_remove_single(self):
        """test the removal of a single element at a time"""
        cms = CountMinSketch(width=1000, depth=5)
        self.assertEqual(cms.add("this is a test", 4), 4)
        self.assertEqual(cms.elements_added, 4)
        self.assertEqual(cms.remove("this is a test"), 3)
        self.assertEqual(cms.remove("this is a test"), 2)
        self.assertEqual(cms.elements_added, 2)

    def test_cms_remove_mult(self):
        """test the removal of multiple elements at a time"""
        cms = CountMinSketch(width=1000, depth=5)
        self.assertEqual(cms.add("this is a test", 16), 16)
        self.assertEqual(cms.elements_added, 16)
        self.assertEqual(cms.remove("this is a test", 4), 12)
        self.assertEqual(cms.elements_added, 12)

    def test_cms_check_min(self):
        """test checking number elements using min algorithm"""
        cms = CountMinSketch(width=1000, depth=5)
        self.assertEqual(cms.add("this is a test", 255), 255)
        self.assertEqual(cms.add("this is another test", 189), 189)
        self.assertEqual(cms.add("this is also a test", 16), 16)
        self.assertEqual(cms.add("this is something to test", 5), 5)

        self.assertEqual(cms.check("this is something to test"), 5)
        self.assertEqual(cms.check("this is also a test"), 16)
        self.assertEqual(cms.check("this is another test"), 189)
        self.assertEqual(cms.check("this is a test"), 255)
        self.assertEqual(cms.elements_added, 5 + 16 + 189 + 255)

    def test_cms_check_min_called(self):
        """test checking number elements using min algorithm called out"""
        cms = CountMinSketch(width=1000, depth=5)
        cms.query_type = None  # type: ignore
        self.assertEqual(cms.add("this is a test", 255), 255)
        self.assertEqual(cms.add("this is another test", 189), 189)
        self.assertEqual(cms.add("this is also a test", 16), 16)
        self.assertEqual(cms.add("this is something to test", 5), 5)

        self.assertEqual(cms.check("this is something to test"), 5)
        self.assertEqual(cms.check("this is also a test"), 16)
        self.assertEqual(cms.check("this is another test"), 189)
        self.assertEqual(cms.check("this is a test"), 255)
        self.assertEqual(cms.elements_added, 5 + 16 + 189 + 255)

    def test_cms_check_mean_called(self):
        """test checking number elements using mean algorithm called out"""
        cms = CountMinSketch(width=1000, depth=5)
        cms.query_type = "mean"
        self.assertEqual(cms.add("this is a test", 255), 255)
        self.assertEqual(cms.add("this is another test", 189), 189)
        self.assertEqual(cms.add("this is also a test", 16), 16)
        self.assertEqual(cms.add("this is something to test", 5), 5)

        self.assertEqual(cms.check("this is something to test"), 5)
        self.assertEqual(cms.check("this is also a test"), 16)
        self.assertEqual(cms.check("this is another test"), 189)
        self.assertEqual(cms.check("this is a test"), 255)
        self.assertEqual(cms.elements_added, 5 + 16 + 189 + 255)

    def test_cms_check_mean_min_called(self):
        """test checking number elements using mean-min algorithm called
        out"""
        cms = CountMinSketch(width=1000, depth=5)
        cms.query_type = "mean-min"
        self.assertEqual(cms.add("this is a test", 255), 255)
        self.assertEqual(cms.add("this is another test", 189), 189)
        self.assertEqual(cms.add("this is also a test", 16), 16)
        self.assertEqual(cms.add("this is something to test", 5), 5)

        self.assertEqual(cms.check("this is something to test"), 5)
        self.assertEqual(cms.check("this is also a test"), 16)
        self.assertEqual(cms.check("this is another test"), 189)
        self.assertEqual(cms.check("this is a test"), 255)
        self.assertEqual(cms.elements_added, 5 + 16 + 189 + 255)

    def test_cms_check_mean_called_even(self):
        """test checking number elements using mean algorithm called out when
        the depth is an even number..."""
        cms = CountMinSketch(width=1000, depth=6)
        cms.query_type = "mean-min"
        self.assertEqual(cms.add("this is a test", 255), 255)
        self.assertEqual(cms.add("this is another test", 189), 189)
        self.assertEqual(cms.add("this is also a test", 16), 16)
        self.assertEqual(cms.add("this is something to test", 5), 5)

        self.assertEqual(cms.check("this is something to test"), 5)
        self.assertEqual(cms.check("this is also a test"), 16)
        self.assertEqual(cms.check("this is another test"), 189)
        self.assertEqual(cms.check("this is a test"), 255)
        self.assertEqual(cms.elements_added, 5 + 16 + 189 + 255)

    def test_cms_export(self):
        """test exporting a count-min sketch"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cms", delete=DELETE_TEMP_FILES) as fobj:
            cms = CountMinSketch(width=1000, depth=5)
            cms.add("this is a test", 100)
            cms.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
        self.assertEqual(md5_out, md5_val)

    def test_cms_bytes(self):
        """test exporting a count-min sketch as bytes"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"
        cms = CountMinSketch(width=1000, depth=5)
        cms.add("this is a test", 100)
        md5_out = hashlib.md5(bytes(cms)).hexdigest()
        self.assertEqual(md5_out, md5_val)

    def test_cms_frombytes(self):
        """test loading a count-min sketch from bytes"""
        cms = CountMinSketch(width=1000, depth=5)
        cms.add("this is a test", 100)
        bytes_out = bytes(cms)

        cms2 = CountMinSketch.frombytes(bytes_out)
        self.assertEqual(bytes(cms2), bytes(cms))
        self.assertEqual(cms2.width, 1000)
        self.assertEqual(cms2.depth, 5)
        self.assertEqual(cms2.check("this is a test"), 100)

    def test_cms_load(self):
        """test loading a count-min sketch from file"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cms", delete=DELETE_TEMP_FILES) as fobj:
            cms = CountMinSketch(width=1000, depth=5)
            self.assertEqual(cms.add("this is a test", 100), 100)
            cms.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5_out, md5_val)

            # try loading directly to file!
            cms2 = CountMinSketch(filepath=fobj.name)
            self.assertEqual(cms2.elements_added, 100)
            self.assertEqual(cms2.check("this is a test"), 100)

    def test_cms_load_diff_hash(self):
        """test loading a count-min sketch from file"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cms", delete=DELETE_TEMP_FILES) as fobj:
            cms = CountMinSketch(width=1000, depth=5)
            self.assertEqual(cms.add("this is a test", 100), 100)
            cms.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5_out, md5_val)

            cms2 = CountMinSketch(filepath=fobj.name, hash_function=different_hash)
            self.assertEqual(cms2.elements_added, 100)
            # should not work since it is a different hash
            self.assertNotEqual(cms.check("this is a test"), True)
            self.assertNotEqual(cms.hashes("this is a test"), cms2.hashes("this is a test"))

    def test_cms_load_invalid_file(self):
        """test loading a count-min sketch from invalid file"""
        filename = "invalid.cms"
        self.assertRaises(InitializationError, lambda: CountMinSketch(filepath=filename))

    def test_cms_different_hash(self):
        """test using a different hash function"""
        cms = CountMinSketch(width=1000, depth=5)
        hashes1 = cms.hashes("this is a test")

        cms2 = CountMinSketch(width=1000, depth=5, hash_function=different_hash)
        hashes2 = cms2.hashes("this is a test")
        self.assertNotEqual(hashes1, hashes2)

    def test_cms_min_val(self):
        """test when we come to the bottom of the 32 bit int
        (stop overflow)"""
        too_large = INT64_T_MAX + 5
        cms = CountMinSketch(width=1000, depth=5)
        cms.remove("this is a test", too_large)
        self.assertEqual(cms.check("this is a test"), INT32_T_MIN)
        self.assertEqual(cms.elements_added, INT64_T_MIN)

    def test_cms_max_val(self):
        """test when we come to the top of the 32 bit int
        (stop overflow)"""
        too_large = INT64_T_MAX + 5
        cms = CountMinSketch(width=1000, depth=5)
        cms.add("this is a test", too_large)
        self.assertEqual(cms.check("this is a test"), INT32_T_MAX)
        self.assertEqual(cms.elements_added, INT64_T_MAX)

    def test_cms_clear(self):
        """test the clear functionality"""
        cms = CountMinSketch(width=1000, depth=5)
        self.assertEqual(cms.add("this is a test", 100), 100)
        self.assertEqual(cms.elements_added, 100)

        cms.clear()
        self.assertEqual(cms.elements_added, 0)
        self.assertEqual(cms.check("this is a test"), 0)

    def test_cms_str(self):
        """test the string representation of the count-min sketch"""
        cms = CountMinSketch(width=1000, depth=5)
        self.assertEqual(cms.add("this is a test", 100), 100)
        msg = (
            "Count-Min Sketch:\n"
            "\tWidth: 1000\n"
            "\tDepth: 5\n"
            "\tConfidence: 0.96875\n"
            "\tError Rate: 0.002\n"
            "\tElements Added: 100"
        )
        self.assertEqual(str(cms), msg)

    def test_cms_join(self):
        """test standard count-min sketch join"""
        cms1 = CountMinSketch(width=1000, depth=5)
        cms2 = CountMinSketch(width=1000, depth=5)

        self.assertEqual(255, cms1.add("this is a test", 255))
        self.assertEqual(189, cms1.add("this is another test", 189))
        self.assertEqual(16, cms1.add("this is also a test", 16))
        self.assertEqual(5, cms1.add("this is something to test", 5))

        self.assertEqual(255, cms2.add("this is a test", 255))
        self.assertEqual(189, cms2.add("this is another test", 189))
        self.assertEqual(16, cms2.add("this is also a test", 16))
        self.assertEqual(5, cms2.add("this is something to test", 5))

        cms1.join(cms2)
        self.assertEqual(255 * 2, cms1.check("this is a test"))
        self.assertEqual(189 * 2, cms1.check("this is another test"))
        self.assertEqual(16 * 2, cms1.check("this is also a test"))
        self.assertEqual(5 * 2, cms1.check("this is something to test"))
        self.assertEqual(cms1.elements_added, (255 + 189 + 16 + 5) * 2)

    def test_cms_join_overflow(self):
        """test count-min sketch overflow"""
        too_large = INT32_T_MAX + 5
        cms = CountMinSketch(width=1000, depth=5)
        cms.add("this is a test", too_large // 2)
        cms.join(cms)
        self.assertEqual(INT32_T_MAX, cms.check("this is a test"))
        self.assertEqual(cms.elements_added, too_large)

        cms.add("this is a test 2 ", INT64_T_MAX // 2)
        cms.join(cms)
        self.assertEqual(cms.elements_added, INT64_T_MAX)

    def test_cms_join_underflow(self):
        """test count-min sketch underflow"""
        too_large = INT32_T_MAX + 5
        cms = CountMinSketch(width=1000, depth=5)
        cms.remove("this is a test", too_large // 2)
        cms.join(cms)
        self.assertEqual(INT32_T_MIN, cms.check("this is a test"))
        self.assertEqual(cms.elements_added, -too_large)

        cms.remove("this is a test 2 ", INT64_T_MAX // 2)
        cms.join(cms)
        self.assertEqual(cms.elements_added, INT64_T_MIN)

    def test_cms_join_mixed_types(self):
        """test count-min, count-mean, and count-meanmin joining"""
        cms = CountMinSketch(width=1000, depth=5)
        cmeans = CountMeanSketch(width=1000, depth=5)
        cmms = CountMeanMinSketch(width=1000, depth=5)

        cms.add("this is a test", 500)
        cmeans.add("this is another test", 500)
        cmms.add("this is yet another test", 500)

        cms.join(cmeans)
        self.assertTrue("this is a test" in cms)
        self.assertTrue("this is another test" in cms)
        self.assertFalse("this is yet another test" in cms)

        cmeans.join(cmms)
        self.assertFalse("this is a test" in cmeans)
        self.assertTrue("this is another test" in cmeans)
        self.assertTrue("this is yet another test" in cmeans)
        self.assertFalse("foobar" in cmeans)

        cmms.join(cms)
        self.assertTrue("this is a test" in cmms)
        self.assertTrue("this is another test" in cmms)
        self.assertTrue("this is yet another test" in cmms)
        self.assertFalse("this is yet another test!" in cmms)

    def test_cms_join_mismatch_width(self):
        """test joining cms with mismatch width"""
        cms1 = CountMinSketch(width=1000, depth=5)
        cms2 = CountMinSketch(width=1001, depth=5)

        try:
            cms1.join(cms2)
        except CountMinSketchError as ex:
            msg = "Unable to merge as the count-min sketches are mismatched"
            self.assertEqual(ex.message, msg)
        else:
            self.assertEqual(True, False)

    def test_cms_join_mismatch_depth(self):
        """test joining cms with mismatch depth"""
        cms1 = CountMinSketch(width=1000, depth=5)
        cms2 = CountMinSketch(width=1000, depth=4)

        try:
            cms1.join(cms2)
        except CountMinSketchError as ex:
            msg = "Unable to merge as the count-min sketches are mismatched"
            self.assertEqual(ex.message, msg)
        else:
            self.assertEqual(True, False)

    def test_cms_mismatch_hash_function(self):
        """test joining when hash functions do not match"""
        cms1 = CountMinSketch(width=1000, depth=5)
        cms2 = CountMinSketch(width=1000, depth=5, hash_function=different_hash)

        def runner():
            """runner"""
            cms1.join(cms2)

        self.assertRaises(CountMinSketchError, runner)
        try:
            cms1.join(cms2)
        except CountMinSketchError as ex:
            msg = "Unable to merge as the count-min sketches are mismatched"
            self.assertEqual(ex.message, msg)
        else:
            self.assertEqual(True, False)

    def test_cms_join_invalid(self):
        """test joing a cms with an invalid type"""
        cms = CountMinSketch(width=1000, depth=5)

        try:
            cms.join(1)  # type: ignore
        except TypeError as ex:
            msg = "Unable to merge a count-min sketch with {}".format("<class 'int'>")
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_cms_invalid_width(self):
        """test invalid width"""

        def runner():
            """runner"""
            CountMinSketch(width=0, depth=5)

        self.assertRaises(InitializationError, runner)
        msg = "CountMinSketch: width and depth must be greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_cms_invalid_depth(self):
        """test invalid width"""

        def runner():
            """runner"""
            CountMinSketch(width=1000, depth=-5)

        self.assertRaises(InitializationError, runner)
        msg = "CountMinSketch: width and depth must be greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_cms_invalid_width_2(self):
        """test invalid width invalid type"""

        def runner():
            """runner"""
            CountMinSketch(width="0.0", depth=5)  # type: ignore

        self.assertRaises(InitializationError, runner)
        msg = "CountMinSketch: width and depth must be greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_cms_invalid_depth_2(self):
        """test invalid depth type"""

        def runner():
            """runner"""
            CountMinSketch(width=1000, depth=[])  # type: ignore

        self.assertRaises(InitializationError, runner)
        msg = "CountMinSketch: width and depth must be greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_cms_invalid_conf(self):
        """test invalid width"""

        def runner():
            """runner"""
            CountMinSketch(confidence=-3.0, error_rate=0.99)

        self.assertRaises(InitializationError, runner)
        msg = "CountMinSketch: confidence must be between 0 and 1, and error rate greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_cms_invalid_err_rate(self):
        """test invalid width"""

        def runner():
            """runner"""
            CountMinSketch(confidence=3.0, error_rate=0)

        self.assertRaises(InitializationError, runner)
        msg = "CountMinSketch: confidence must be between 0 and 1, and error rate greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_cms_invalid_conf_2(self):
        """test invalid width invalid type"""

        def runner():
            """runner"""
            CountMinSketch(confidence=3.0, error_rate="0.99")  # type: ignore

        self.assertRaises(InitializationError, runner)
        msg = "CountMinSketch: confidence must be between 0 and 1, and error rate greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_cms_invalid_err_rate_2(self):
        """test invalid error rate invalid type"""

        def runner():
            """runner"""
            CountMinSketch(width=1000, depth=[])  # type: ignore

        self.assertRaises(InitializationError, runner)
        msg = "CountMinSketch: width and depth must be greater than 0"
        try:
            runner()
        except InitializationError as ex:
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)


class TestHeavyHitters(unittest.TestCase):
    """Test the default heavy hitters implementation"""

    def test_heavyhitters_init_wd(self):
        """test initializing heavy hitters"""
        hh1 = HeavyHitters(num_hitters=1000, width=1000, depth=5)
        self.assertEqual(hh1.width, 1000)
        self.assertEqual(hh1.depth, 5)
        self.assertEqual(hh1.confidence, 0.96875)
        self.assertEqual(hh1.error_rate, 0.002)
        self.assertEqual(hh1.elements_added, 0)
        self.assertEqual(hh1.heavy_hitters, dict())
        self.assertEqual(hh1.number_heavy_hitters, 1000)

    def test_heavyhitters_init_ce(self):
        """test initializing heavy hitters"""
        hh1 = HeavyHitters(num_hitters=1000, confidence=0.96875, error_rate=0.002)
        self.assertEqual(hh1.width, 1000)
        self.assertEqual(hh1.depth, 5)
        self.assertEqual(hh1.confidence, 0.96875)
        self.assertEqual(hh1.error_rate, 0.002)
        self.assertEqual(hh1.elements_added, 0)
        self.assertEqual(hh1.heavy_hitters, dict())
        self.assertEqual(hh1.number_heavy_hitters, 1000)

    def test_heavyhitters_add(self):
        """test adding things (singular) to the heavy hitters"""
        hh1 = HeavyHitters(num_hitters=2, width=1000, depth=5)
        self.assertEqual(hh1.add("this is a test"), 1)
        self.assertEqual(hh1.add("this is a test"), 2)
        self.assertEqual(hh1.add("this is a test"), 3)
        self.assertEqual(hh1.add("this is also a test"), 1)
        self.assertEqual(hh1.add("this is not a test"), 1)
        self.assertEqual(hh1.add("this is not a test"), 2)
        self.assertEqual(hh1.heavy_hitters, {"this is a test": 3, "this is not a test": 2})
        self.assertEqual(hh1.add("this is also a test"), 2)
        self.assertEqual(hh1.add("this is also a test"), 3)
        self.assertEqual(hh1.add("this is also a test"), 4)
        self.assertEqual(hh1.heavy_hitters, {"this is a test": 3, "this is also a test": 4})

    def test_heavyhitters_add_mult(self):
        """test adding things (multiple) to the heavy hitters"""
        hh1 = HeavyHitters(num_hitters=2, width=1000, depth=5)
        self.assertEqual(hh1.add("this is a test", 3), 3)
        self.assertEqual(hh1.add("this is also a test"), 1)
        self.assertEqual(hh1.add("this is not a test", 2), 2)
        self.assertEqual(hh1.heavy_hitters, {"this is a test": 3, "this is not a test": 2})
        self.assertEqual(hh1.add("this is also a test", 3), 4)
        self.assertEqual(hh1.heavy_hitters, {"this is a test": 3, "this is also a test": 4})
        self.assertEqual(hh1.add("this is not a test", 2), 4)
        self.assertEqual(hh1.add("this is not a test", 2), 6)
        self.assertEqual(hh1.add("this is not a test", 2), 8)
        self.assertEqual(hh1.add("this is not a test", 2), 10)
        self.assertEqual(hh1.heavy_hitters, {"this is not a test": 10, "this is also a test": 4})

    def test_hh_remove(self):
        """test remove from heavy hitters exception"""
        hh1 = HeavyHitters(num_hitters=2, width=1000, depth=5)
        self.assertEqual(hh1.add("this is a test", 3), 3)
        self.assertRaises(NotSupportedError, lambda: hh1.remove("this is a test"))

    def test_hh_remove_msg(self):
        """test remove from heavy hitters exception message"""
        hh1 = HeavyHitters(num_hitters=2, width=1000, depth=5)
        self.assertEqual(hh1.add("this is a test", 3), 3)
        try:
            hh1.remove("this is a test")
        except NotSupportedError as ex:
            msg = (
                "Unable to remove elements in the HeavyHitters "
                "class as it is an unsupported action (and does not "
                "make sense)!"
            )
            self.assertEqual(str(ex), msg)
        else:
            self.assertEqual(True, False)

    def test_hh_clear(self):
        """test clearing out the heavy hitters object"""
        hh1 = HeavyHitters(num_hitters=1000, width=1000, depth=5)
        self.assertEqual(hh1.width, 1000)
        self.assertEqual(hh1.depth, 5)
        self.assertEqual(hh1.confidence, 0.96875)
        self.assertEqual(hh1.error_rate, 0.002)
        self.assertEqual(hh1.elements_added, 0)
        self.assertEqual(hh1.heavy_hitters, dict())
        self.assertEqual(hh1.number_heavy_hitters, 1000)

        self.assertEqual(hh1.add("this is a test", 3), 3)
        self.assertEqual(hh1.elements_added, 3)
        self.assertEqual(hh1.heavy_hitters, {"this is a test": 3})

        hh1.clear()
        self.assertEqual(hh1.elements_added, 0)
        self.assertEqual(hh1.heavy_hitters, dict())

    def test_hh_export(self):
        """test exporting a heavy hitters sketch"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cms", delete=DELETE_TEMP_FILES) as fobj:
            hh1 = HeavyHitters(num_hitters=1000, width=1000, depth=5)
            hh1.add("this is a test", 100)
            hh1.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
        self.assertEqual(md5_out, md5_val)

    def test_hh_load(self):
        """test loading a heavy hitters from file"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cms", delete=DELETE_TEMP_FILES) as fobj:
            hh1 = HeavyHitters(num_hitters=1000, width=1000, depth=5)
            self.assertEqual(hh1.add("this is a test", 100), 100)
            self.assertEqual(hh1.elements_added, 100)
            self.assertEqual(hh1.heavy_hitters, {"this is a test": 100})
            hh1.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5_out, md5_val)

            # try loading directly to file!
            hh2 = HeavyHitters(num_hitters=1000, filepath=fobj.name)
            self.assertEqual(hh2.width, 1000)
            self.assertEqual(hh2.depth, 5)
            self.assertEqual(hh2.elements_added, 100)
            self.assertEqual(hh2.check("this is a test"), 100)
            # show on load that the tracking of heavy hitters is gone
            self.assertEqual(hh2.heavy_hitters, dict())
            self.assertEqual(hh2.add("this is a test", 1), 101)
            self.assertEqual(hh2.heavy_hitters, {"this is a test": 101})

    def test_hh_bytes(self):
        """test exporting a heavy hitters sketch as bytes"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"

        hh1 = HeavyHitters(num_hitters=1000, width=1000, depth=5)
        hh1.add("this is a test", 100)
        self.assertEqual(hashlib.md5(bytes(hh1)).hexdigest(), md5_val)

    def test_hh_frombytes(self):
        """testinitializing a heavy hitters from bytes"""
        hh1 = HeavyHitters(num_hitters=1000, width=1000, depth=5)
        hh1.add("this is a test", 100)
        bytes_out = bytes(hh1)

        hh2 = HeavyHitters.frombytes(bytes_out, num_hitters=500)
        self.assertEqual(hh2.width, 1000)
        self.assertEqual(hh2.depth, 5)
        self.assertEqual(hh2.number_heavy_hitters, 500)
        self.assertEqual(hh2.elements_added, 100)
        self.assertEqual(bytes(hh2), bytes(hh1))
        self.assertEqual(hh2.check("this is a test"), 100)

    def test_hh_str(self):
        """test the string representation of the heavy hitters sketch"""
        hh1 = HeavyHitters(num_hitters=2, width=1000, depth=5)
        self.assertEqual(hh1.add("this is a test", 100), 100)
        msg = (
            "Heavy Hitters Count-Min Sketch:\n"
            "\tWidth: 1000\n"
            "\tDepth: 5\n"
            "\tConfidence: 0.96875\n"
            "\tError Rate: 0.002\n"
            "\tElements Added: 100\n"
            "\tNumber Hitters: 2\n"
            "\tNumber Recorded: 1"
        )
        self.assertEqual(str(hh1), msg)

    def test_hh_join(self):
        """test that stream threshold raises exception"""
        hh1 = HeavyHitters(num_hitters=2, width=1000, depth=5)
        hh2 = HeavyHitters(num_hitters=2, width=1000, depth=5)
        self.assertRaises(NotSupportedError, lambda: hh1.join(hh2))


class TestCountMeanSketch(unittest.TestCase):
    """test the basic count-mean sketch"""

    def test_default_count_mean_query(self):
        """test the default query of the count-mean sketch"""
        cms = CountMeanSketch(width=1000, depth=5)
        self.assertEqual(cms.query_type, "mean")


class TestCountMeanMinSketch(unittest.TestCase):
    """test the basic count-mean-min sketch"""

    def test_def_count_mean_min_query(self):
        """test the default query of the count-mean-min sketch"""
        cms = CountMeanMinSketch(width=1000, depth=5)
        self.assertEqual(cms.query_type, "mean-min")


class TestMatchesCLibrary(unittest.TestCase):
    """mean and mean-min give the same estimates as the C library (count-min-sketch)"""

    def test_mean_rounds_toward_zero(self):
        """C integer division rounds toward zero; Python's // rounded bins summing to -1 down to -1"""
        cms = CountMeanSketch(width=10, depth=2)
        cms.add_alt([0, 1], -1)  # row 0 column 0 and row 1 column 1 hold -1
        self.assertEqual(0, cms.check_alt([0, 0]))  # bins -1 and 0: -1 / 2 is 0 in C

    def test_mean_min_rounds_toward_zero(self):
        """the noise term rounds toward zero, as in C"""
        cms = CountMeanMinSketch(width=3, depth=1)
        cms.add_alt([0], 5)
        cms.add_alt([1], -3)  # elements_added is 2
        self.assertEqual(6, cms.check_alt([0]))  # 5 - (2 - 5) / 2: C gives 6, Python's // gave 7

    def test_mean_min_empty_bins(self):
        """bins with no count still have the noise subtracted, as in C (Python returned 0)"""
        cms = CountMeanMinSketch(width=10, depth=1)
        cms.add_alt([1], 21)
        self.assertEqual(-2, cms.check_alt([0]))  # 0 - 21 / 9

    def test_mean_min_is_clamped(self):
        """the estimate is clamped to the range of a bin, as in C"""
        cms = CountMeanMinSketch(width=2, depth=1)
        cms.add_alt([0], INT32_T_MAX)
        for _ in range(3):
            cms.add_alt([1], -INT32_T_MAX)  # elements_added goes to -2 * INT32_T_MAX
        self.assertEqual(INT32_T_MAX, cms.check_alt([0]))  # 4 * INT32_T_MAX before clamping
        self.assertEqual(INT32_T_MAX, cms.add_alt([0], 0))

    def test_in_needs_a_positive_estimate(self):
        """`in` is true only when the estimated count is positive"""
        cms = CountMinSketch(width=100, depth=3)
        cms.add("negative", -5)
        self.assertFalse("negative" in cms)
        cms.add("positive", 5)
        self.assertTrue("positive" in cms)

        def column_hash(key, depth=1):  # "never added" uses column 0 of every row, other keys column 1
            return [0 if key == "never added" else 1] * depth

        cmm = CountMeanMinSketch(width=10, depth=3, hash_function=column_hash)
        cmm.add("added", 21)
        self.assertEqual(-2, cmm.check("never added"))  # 0 - 21 / 9, as in C
        self.assertFalse("never added" in cmm)
        self.assertTrue("added" in cmm)


class TestStreamThreshold(unittest.TestCase):
    """Test the default stream threshold implementation"""

    def test_streamthreshold_init_wd(self):
        """test initializing the stream threshold using width and depth"""
        st1 = StreamThreshold(threshold=1000, width=1000, depth=5)
        self.assertEqual(st1.width, 1000)
        self.assertEqual(st1.depth, 5)
        self.assertEqual(st1.confidence, 0.96875)
        self.assertEqual(st1.error_rate, 0.002)
        self.assertEqual(st1.elements_added, 0)
        self.assertEqual(st1.meets_threshold, dict())
        self.assertEqual(st1.threshold, 1000)

    def test_streamthreshold_init_ec(self):
        """test initializing the stream threshold using error rate and
        confidence"""
        st1 = StreamThreshold(threshold=1000, confidence=0.96875, error_rate=0.002)
        self.assertEqual(st1.width, 1000)
        self.assertEqual(st1.depth, 5)
        self.assertEqual(st1.confidence, 0.96875)
        self.assertEqual(st1.error_rate, 0.002)
        self.assertEqual(st1.elements_added, 0)
        self.assertEqual(st1.meets_threshold, dict())
        self.assertEqual(st1.threshold, 1000)

    def test_streamthreshold_add(self):
        """test adding elements to the stream threshold in singular"""
        st1 = StreamThreshold(threshold=2, width=1000, depth=5)
        self.assertEqual(st1.add("this is a test"), 1)
        self.assertEqual(st1.meets_threshold, dict())
        self.assertEqual(st1.add("this is a test"), 2)
        self.assertEqual(st1.meets_threshold, {"this is a test": 2})
        self.assertEqual(st1.add("this is not a test"), 1)
        self.assertEqual(st1.meets_threshold, {"this is a test": 2})
        self.assertEqual(st1.add("this is a test"), 3)
        self.assertEqual(st1.meets_threshold, {"this is a test": 3})
        self.assertEqual(st1.add("this is not a test"), 2)
        self.assertEqual(st1.add("this is still not a test"), 1)
        self.assertEqual(st1.meets_threshold, {"this is a test": 3, "this is not a test": 2})
        self.assertEqual(st1.elements_added, 6)

    def test_streamthreshold_add_mult(self):
        """test adding elements to the stream threshold in multiple"""
        st1 = StreamThreshold(threshold=10, width=1000, depth=5)
        self.assertEqual(st1.add("this is a test", 5), 5)
        self.assertEqual(st1.meets_threshold, dict())
        self.assertEqual(st1.add("this is a test", 5), 10)
        self.assertEqual(st1.meets_threshold, {"this is a test": 10})
        self.assertEqual(st1.add("this is not a test", 9), 9)
        self.assertEqual(st1.meets_threshold, {"this is a test": 10})
        self.assertEqual(st1.add("this is a test", 20), 30)
        self.assertEqual(st1.meets_threshold, {"this is a test": 30})
        self.assertEqual(st1.add("this is not a test", 2), 11)
        self.assertEqual(st1.meets_threshold, {"this is a test": 30, "this is not a test": 11})
        self.assertEqual(st1.elements_added, 41)

    def test_streamthreshold_clear(self):
        """test clearing the stream threshold"""
        st1 = StreamThreshold(threshold=10, width=1000, depth=5)
        self.assertEqual(st1.add("this is a test", 5), 5)
        self.assertEqual(st1.meets_threshold, dict())
        self.assertEqual(st1.add("this is a test", 5), 10)
        self.assertEqual(st1.meets_threshold, {"this is a test": 10})
        self.assertEqual(st1.add("this is not a test", 9), 9)
        self.assertEqual(st1.meets_threshold, {"this is a test": 10})
        self.assertEqual(st1.add("this is a test", 20), 30)
        self.assertEqual(st1.meets_threshold, {"this is a test": 30})
        self.assertEqual(st1.add("this is not a test", 2), 11)
        self.assertEqual(st1.meets_threshold, {"this is a test": 30, "this is not a test": 11})
        self.assertEqual(st1.elements_added, 41)

        st1.clear()
        self.assertEqual(st1.meets_threshold, dict())
        self.assertEqual(st1.elements_added, 0)

    def test_streamthreshold_remove(self):
        """test removing elements from the stream threshold singular"""
        st1 = StreamThreshold(threshold=10, width=1000, depth=5)
        self.assertEqual(st1.add("this is a test", 5), 5)
        self.assertEqual(st1.meets_threshold, dict())
        self.assertEqual(st1.add("this is a test", 5), 10)
        self.assertEqual(st1.meets_threshold, {"this is a test": 10})
        self.assertEqual(st1.add("this is not a test", 9), 9)
        self.assertEqual(st1.meets_threshold, {"this is a test": 10})
        self.assertEqual(st1.add("this is a test", 20), 30)
        self.assertEqual(st1.meets_threshold, {"this is a test": 30})
        self.assertEqual(st1.add("this is not a test", 2), 11)
        self.assertEqual(st1.meets_threshold, {"this is a test": 30, "this is not a test": 11})
        self.assertEqual(st1.remove("this is a test"), 29)
        self.assertEqual(st1.meets_threshold, {"this is a test": 29, "this is not a test": 11})
        self.assertEqual(st1.remove("this is not a test"), 10)
        self.assertEqual(st1.remove("this is not a test"), 9)
        self.assertEqual(st1.meets_threshold, {"this is a test": 29})

        self.assertEqual(st1.elements_added, 38)

    def test_streamthreshold_rem_mult(self):
        """test adding elements to the stream threshold in multiple"""
        st1 = StreamThreshold(threshold=10, width=1000, depth=5)
        self.assertEqual(st1.add("this is a test", 30), 30)
        self.assertEqual(st1.add("this is not a test", 11), 11)
        self.assertEqual(st1.meets_threshold, {"this is a test": 30, "this is not a test": 11})
        self.assertEqual(st1.elements_added, 41)
        self.assertEqual(st1.remove("this is not a test", 2), 9)
        self.assertEqual(st1.meets_threshold, {"this is a test": 30})
        self.assertEqual(st1.elements_added, 39)

    def test_streamthreshold_export(self):
        """test exporting a stream threshold sketch"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cms", delete=DELETE_TEMP_FILES) as fobj:
            st1 = StreamThreshold(threshold=10, width=1000, depth=5)
            st1.add("this is a test", 100)
            st1.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
        self.assertEqual(md5_out, md5_val)

    def test_streamthreshold_load(self):
        """test loading a stream threshold sketch from file"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".cms", delete=DELETE_TEMP_FILES) as fobj:
            st1 = StreamThreshold(threshold=10, width=1000, depth=5)
            self.assertEqual(st1.add("this is a test", 100), 100)
            self.assertEqual(st1.elements_added, 100)
            self.assertEqual(st1.meets_threshold, {"this is a test": 100})
            st1.export(fobj.name)
            md5_out = calc_file_md5(fobj.name)
            self.assertEqual(md5_out, md5_val)

            # try loading directly to file!
            st2 = StreamThreshold(threshold=10, filepath=fobj.name)
            self.assertEqual(st2.width, 1000)
            self.assertEqual(st2.depth, 5)
            self.assertEqual(st2.elements_added, 100)
            self.assertEqual(st2.check("this is a test"), 100)
            # show on load that the tracking of stream threshold is gone
            self.assertEqual(st2.meets_threshold, dict())
            self.assertEqual(st2.add("this is a test", 1), 101)
            self.assertEqual(st2.meets_threshold, {"this is a test": 101})

    def test_streamthreshold_bytes(self):
        """test exporting a streaming threshold as bytes"""
        md5_val = "fb1c39dd1a73f1ef0d7fc79f60fc028e"
        st1 = StreamThreshold(threshold=10, width=1000, depth=5)
        st1.add("this is a test", 100)
        bytes_out = bytes(st1)
        self.assertEqual(hashlib.md5(bytes_out).hexdigest(), md5_val)

    def test_streamthreshold_frombytes(self):
        """testinitializing a heavy hitters from bytes"""
        st1 = StreamThreshold(threshold=10, width=1000, depth=5)
        st1.add("this is a test", 100)
        bytes_out = bytes(st1)

        st2 = StreamThreshold.frombytes(bytes_out, threshold=10)
        self.assertEqual(st2.width, 1000)
        self.assertEqual(st2.depth, 5)
        self.assertEqual(st2.threshold, 10)
        self.assertEqual(st2.elements_added, 100)
        self.assertEqual(bytes(st2), bytes(st1))
        self.assertEqual(st2.check("this is a test"), 100)
        # show on load that the tracking of stream threshold is gone
        self.assertEqual(st2.meets_threshold, dict())
        self.assertEqual(st2.add("this is a test", 1), 101)
        self.assertEqual(st2.meets_threshold, {"this is a test": 101})

    def test_streamthreshold_str(self):
        """test the string representation of the stream threshold sketch"""
        st1 = StreamThreshold(threshold=10, width=1000, depth=5)
        self.assertEqual(st1.add("this is a test", 100), 100)
        msg = (
            "Stream Threshold Count-Min Sketch:\n"
            "\tWidth: 1000\n"
            "\tDepth: 5\n"
            "\tConfidence: 0.96875\n"
            "\tError Rate: 0.002\n"
            "\tElements Added: 100\n"
            "\tThreshold: 10\n"
            "\tNumber Meeting Threshold: 1"
        )
        self.assertEqual(str(st1), msg)

    def test_streamthreshold_join(self):
        """test that stream threshold raises exception"""
        st1 = StreamThreshold(threshold=1000, width=1000, depth=5)
        st2 = StreamThreshold(threshold=1000, width=1000, depth=5)
        self.assertRaises(NotSupportedError, lambda: st1.join(st2))


class TestNegativeCounts(unittest.TestCase):
    def test_heavy_hitters_reject_negative(self):
        """a negative count is a removal, which HeavyHitters does not support (it lowered the count)"""
        hh = HeavyHitters(num_hitters=2, width=100, depth=3)
        hh.add("a", 5)
        self.assertRaises(NotSupportedError, hh.add, "a", -3)
        self.assertEqual(hh.check("a"), 5)

    def test_stream_threshold_negative_drops_key(self):
        """a negative count that drops a key below the threshold stops tracking it (it stayed tracked)"""
        st = StreamThreshold(threshold=10, width=100, depth=3)
        st.add("a", 12)
        st.add("a", -11)
        self.assertEqual(st.check("a"), 1)
        self.assertEqual(st.meets_threshold, {})

    def test_count_min_sketch_keeps_negative(self):
        """a plain Count-Min Sketch still accepts negative counts"""
        cms = CountMinSketch(width=100, depth=3)
        self.assertEqual(cms.add("a", -2), -2)


class TestTrackedQueryType(unittest.TestCase):
    def test_tracked_sketches_cannot_change_query_type(self):
        """changing the query type left the tracked counts computed with the old one"""
        hh = HeavyHitters(num_hitters=2, width=100, depth=3)
        st = StreamThreshold(threshold=2, width=100, depth=3)
        for sketch in (hh, st):
            with self.subTest(cls=type(sketch).__name__):
                sketch.query_type = "min"  # the same value is fine
                with self.assertRaises(NotSupportedError):
                    sketch.query_type = "mean"
                self.assertEqual(sketch.query_type, "min")


class TestCountMinSketchReviewFixes(unittest.TestCase):
    """Regression tests for issues found in code review"""

    def test_frombytes_keeps_class_and_query_type(self):
        """frombytes on a subclass returns that subclass (it returned a 'min' CountMinSketch)"""
        for cls, query in ((CountMinSketch, "min"), (CountMeanSketch, "mean"), (CountMeanMinSketch, "mean-min")):
            sketch = cls(width=100, depth=5)
            for i in range(300):
                sketch.add(str(i % 40))
            loaded = cls.frombytes(bytes(sketch))
            self.assertIs(cls, type(loaded))
            self.assertEqual(query, loaded.query_type)
            self.assertEqual(bytes(sketch), bytes(loaded))
            self.assertEqual([sketch.check(str(i)) for i in range(40)], [loaded.check(str(i)) for i in range(40)])
        hh = HeavyHitters.frombytes(bytes(HeavyHitters(width=10, depth=3)), num_hitters=5)
        self.assertIs(HeavyHitters, type(hh))
        st = StreamThreshold.frombytes(bytes(StreamThreshold(width=10, depth=3)), threshold=7)
        self.assertIs(StreamThreshold, type(st))
        self.assertEqual(7, st.threshold)

    def test_mean_min_single_column(self):
        """mean-min with a width of 1 uses each row's count (it divided by zero)"""
        sketch = CountMeanMinSketch(width=1, depth=3)
        self.assertEqual(1, sketch.add("a"))
        self.assertEqual(3, sketch.add("b", 2))
        self.assertEqual(3, sketch.check("a"))  # every key shares the single column
        self.assertEqual(2, sketch.remove("a"))

    def test_join_keeps_saturation(self):
        """joining a saturated bin keeps it saturated (it became a finite, wrong count)"""
        first, second = CountMinSketch(width=10, depth=3), CountMinSketch(width=10, depth=3)
        first.remove("x", 10)
        second.add("x", 2**31)  # clamped to INT32_T_MAX
        first.join(second)
        self.assertEqual(INT32_T_MAX, first.check("x"))  # was INT32_T_MAX - 10

        first, second = CountMinSketch(width=10, depth=3), CountMinSketch(width=10, depth=3)
        first.add("x", 10)
        second.remove("x", 2**31 + 5)  # clamped to INT32_T_MIN
        first.join(second)
        self.assertEqual(INT32_T_MIN, first.check("x"))

    def test_heavy_hitters_invalid_num_hitters(self):
        """num_hitters must be a positive integer (0 failed on the first add)"""
        for value in (0, -1, 1.5, True, "3"):
            self.assertRaises(InitializationError, HeavyHitters, num_hitters=value, width=10, depth=3)
        self.assertRaises(InitializationError, HeavyHitters.frombytes, bytes(CountMinSketch(10, 3)), num_hitters=0)

    def test_invalid_confidence(self):
        """a confidence of 1 or more raises InitializationError (it raised a math domain error)"""
        msg = "CountMinSketch: confidence must be between 0 and 1, and error rate greater than 0"
        for confidence in (1.0, 1.5, 0.0):
            with self.assertRaises(InitializationError) as context:
                CountMinSketch(confidence=confidence, error_rate=0.1)
            self.assertEqual(msg, str(context.exception))
        self.assertEqual(1, CountMinSketch(confidence=1e-20, error_rate=0.1).depth)  # at least one row

    def test_add_remove_clamp_both_limits(self):
        """negative counts clamp at the opposite limit (they raised OverflowError)"""
        sketch = CountMinSketch(width=10, depth=3)
        self.assertEqual(INT32_T_MIN, sketch.add("a", -3000000000))
        self.assertEqual(INT32_T_MAX, sketch.remove("b", -3000000000))
        self.assertEqual(INT32_T_MIN, sketch.check("a"))
        self.assertEqual(INT32_T_MAX, sketch.check("b"))

    def test_saturated_count_stays_saturated(self):
        """a count at a limit is unknown, so remove and add leave it there (it became a finite, wrong count)"""
        sketch = CountMinSketch(width=1000, depth=5)
        sketch.add("a", 2**31 + 10)  # clamped to INT32_T_MAX
        self.assertEqual(INT32_T_MAX, sketch.remove("a", 2**31 - 1))  # was 0, but 11 are left
        self.assertTrue("a" in sketch)

        sketch.remove("b", 2**31 + 10)  # clamped to INT32_T_MIN
        self.assertEqual(INT32_T_MIN, sketch.add("b", 2**31))  # was 0
        self.assertEqual(INT32_T_MIN, sketch.check("b"))

    def test_saturated_row_does_not_stop_other_rows(self):
        """only the saturated rows keep their count; the other rows still change"""
        for limit, change, others in ((INT32_T_MAX, -2, 3), (INT32_T_MIN, 2, 7)):
            sketch = CountMinSketch(width=10, depth=3)
            sketch.add("a", 5)
            hashes = sketch.hashes("a")
            sketch._bins[hashes[0] % sketch.width] = limit
            sketch.add("a", change)
            rows = [sketch._bins[(h % sketch.width) + i * sketch.width] for i, h in enumerate(hashes)]
            self.assertEqual([limit, others, others], rows)

    def test_stream_threshold_keeps_saturated_element(self):
        """an element whose count is saturated is still above the threshold after a remove"""
        stream = StreamThreshold(threshold=5, width=1000, depth=5)
        stream.add("a", 2**31 + 10)
        stream.remove("a", 2**31 - 1)  # 11 are left
        self.assertEqual({"a": INT32_T_MAX}, stream.meets_threshold)

    def test_add_clamps_each_row(self):
        """an add that clamps in one row still updates every other row"""
        sketch = CountMinSketch(width=10, depth=3)
        hashes = sketch.hashes("a")
        first_bin = hashes[0] % sketch.width
        sketch._bins[first_bin] = INT32_T_MAX - 1  # only the first row is near the limit
        sketch.add("a", 5)
        rows = [sketch._bins[(h % sketch.width) + i * sketch.width] for i, h in enumerate(hashes)]
        self.assertEqual([INT32_T_MAX, 5, 5], rows)
        self.assertEqual(5, sketch.elements_added)

    def test_elements_added_clamps_both_limits(self):
        """elements_added stays within a signed 64-bit integer"""
        sketch = CountMinSketch(width=10, depth=3)
        sketch.add("a", INT64_T_MIN)
        sketch.add("a", -5)
        self.assertEqual(INT64_T_MIN, sketch.elements_added)
        sketch.remove("a", INT64_T_MIN)
        sketch.remove("a", INT64_T_MIN)
        self.assertEqual(INT64_T_MAX, sketch.elements_added)

    def test_fractional_width_or_depth(self):
        """a width or depth below 1 raises InitializationError (0.5 divided by zero)"""
        for width, depth in ((0.5, 3), (10, 0.5)):
            self.assertRaises(InitializationError, CountMinSketch, width=width, depth=depth)
        self.assertEqual(10, CountMinSketch(width=10.7, depth=3).width)  # still truncated, as before

    def test_heavy_hitters_smallest_count(self):
        """heavy hitters keep the largest counts, without evicting on every new key"""
        hh = HeavyHitters(num_hitters=3, width=1000, depth=5)
        for key, count in (("a", 10), ("b", 20), ("c", 30)):
            hh.add(key, count)
        hh.add("d", 5)  # smaller than every tracked count: not tracked
        self.assertEqual({"a": 10, "b": 20, "c": 30}, hh.heavy_hitters)
        hh.add("a", 15)  # the smallest grows to 25, so "b" is now the smallest
        hh.add("e", 21)  # larger than "b" (20): replaces it
        self.assertEqual({"a": 25, "c": 30, "e": 21}, hh.heavy_hitters)
        hh.add("f", 21)  # ties with the smallest ("e"): not tracked
        self.assertEqual({"a": 25, "c": 30, "e": 21}, hh.heavy_hitters)
        hh.add("g", 22)  # larger than "e" (21): replaces it
        self.assertEqual({"a": 25, "c": 30, "g": 22}, hh.heavy_hitters)

    def test_clear_in_place(self):
        """clear() zeroes the same bins"""
        sketch = CountMinSketch(width=100, depth=5)
        bins = sketch._bins
        for i in range(500):
            sketch.add(str(i))
        sketch.clear()
        self.assertIs(bins, sketch._bins)
        self.assertEqual(0, sum(1 for x in sketch._bins if x))
        self.assertEqual(500, len(sketch._bins))
        self.assertEqual(0, sketch.elements_added)


class TestHashCount(unittest.TestCase):
    def test_alt_methods_need_one_hash_per_row(self):
        """too few hashes updated only some rows; too many raised IndexError"""
        cms = CountMinSketch(width=100, depth=5)
        cms.add("a", 5)
        for hashes in (cms.hashes("a")[:2], cms.hashes("a", 7)):
            with self.subTest(n=len(hashes)):
                self.assertRaises(CountMinSketchError, cms.add_alt, hashes)
                self.assertRaises(CountMinSketchError, cms.remove_alt, hashes)
                self.assertRaises(CountMinSketchError, cms.check_alt, hashes)
        self.assertEqual(cms.check("a"), 5)


class TestStreamThresholdValidation(unittest.TestCase):
    def test_threshold_must_be_an_integer(self):
        """a threshold that is not an integer is rejected up front (it failed on the first add)"""
        for threshold in (None, "10", 1.5, True):
            with self.subTest(threshold=threshold):
                self.assertRaises(InitializationError, StreamThreshold, width=10, depth=2, threshold=threshold)
        self.assertEqual(StreamThreshold(width=10, depth=2, threshold=-1).threshold, -1)


class TestTrackedElementsAreCopies(unittest.TestCase):
    def test_heavy_hitters_copy(self):
        """changing the returned heavy hitters does not change the sketch (it corrupted it)"""
        hh = HeavyHitters(num_hitters=2, width=100, depth=3)
        hh.add("a", 5)
        hh.add("b", 3)
        hh.heavy_hitters.clear()
        self.assertEqual(hh.heavy_hitters, {"a": 5, "b": 3})
        hh.add("c", 10)
        self.assertEqual(hh.heavy_hitters, {"a": 5, "c": 10})

    def test_meets_threshold_copy(self):
        """changing the returned elements does not change the sketch"""
        st = StreamThreshold(threshold=2, width=100, depth=3)
        st.add("a", 5)
        st.meets_threshold.clear()
        self.assertEqual(st.meets_threshold, {"a": 5})


class TestCountMinSketchLoadValidation(unittest.TestCase):
    def test_cms_frombytes_wrong_size(self):
        """truncated data, a zero width, or another structure's export raises InitializationError"""
        from struct import pack

        from probables import BloomFilter

        cms = CountMinSketch(width=100, depth=5)
        cms.add("this is a test")
        data = bytes(cms)
        zero_width = pack("IIq", 0, 5, 0)
        bloom_data = bytes(BloomFilter(est_elements=10, false_positive_rate=0.05))
        for bad in (data[4:], data + b"\x00" * 4, zero_width, bloom_data, b""):
            with self.subTest(size=len(bad)):
                self.assertRaises(InitializationError, CountMinSketch.frombytes, bad)
                self.assertRaises(InitializationError, HeavyHitters.frombytes, bad)


if __name__ == "__main__":
    unittest.main()
