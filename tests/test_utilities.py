#!/usr/bin/env python3
"""probables utilitites tests"""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))

from probables.utilities import (  # noqa: E402
    Bitarray,
    MMap,
    deprecated,
    get_x_bits,
    is_hex_string,
    is_valid_file,
    resolve_path,
)
from tests.utilities import NamedTemporaryFile, _version_tuple, different_hash, fail_after  # noqa: E402

DELETE_TEMP_FILES = True


class TestKeywordOnlyArguments(unittest.TestCase):
    def test_only_sizing_arguments_are_positional(self):
        """arguments after the sizing ones must be named (RotatingBloomFilter(10, 0.1, "/x") set max_queue_size)"""
        import probables as pb

        b = bytes(pb.BloomFilter(10, 0.1))
        cases = [
            lambda: pb.BloomFilter(10, 0.1, "/x"),
            lambda: pb.CountingBloomFilter(10, 0.1, "/x"),
            lambda: pb.ExpandingBloomFilter(10, 0.1, "/x"),
            lambda: pb.RotatingBloomFilter(10, 0.1, "/x"),
            lambda: pb.BloomFilter.frombytes(b, None),
            lambda: pb.RotatingBloomFilter.frombytes(b, 5),
            lambda: pb.CountMinSketch(10, 2, 0.9),
            lambda: pb.HeavyHitters(5, 10, 2, 0.9),
            lambda: pb.StreamThreshold(5, 10, 2, 0.9),
            lambda: pb.CuckooFilter(100, 4),
            lambda: pb.HyperLogLog(10, None),
            lambda: pb.QuotientFilter(8, False),
            lambda: pb.CountingQuotientFilter(8, False),
        ]
        for i, make in enumerate(cases):
            with self.subTest(case=i):
                self.assertRaises(TypeError, make)
        self.assertEqual(pb.RotatingBloomFilter(10, 0.1, max_queue_size=5).max_queue_size, 5)


class TestHashValueParameter(unittest.TestCase):
    def test_alt_methods_take_hash_value(self):
        """the pre-hashed value is `hash_value` everywhere (it was `_hash`, or `value` in HyperLogLogPlusPlus)"""
        from probables import CountingQuotientFilter, HyperLogLog, HyperLogLogPlusPlus, QuotientFilter

        for sketch in (HyperLogLog(), HyperLogLogPlusPlus()):
            sketch.add_alt(hash_value=12345)
            self.assertEqual(len(sketch), 1)
        qf = QuotientFilter(quotient=8)
        qf.add_alt(hash_value=12345)
        self.assertTrue(qf.check_alt(hash_value=12345))
        qf.remove_alt(hash_value=12345)
        cqf = CountingQuotientFilter(quotient=8)
        self.assertEqual(cqf.add_alt(hash_value=12345, num_els=2), 2)
        self.assertEqual(cqf.check_alt(hash_value=12345), 2)
        self.assertEqual(cqf.remove_alt(hash_value=12345), 1)


class TestMissingFile(unittest.TestCase):
    def test_missing_filepath_raises(self):
        """a filepath that does not exist raises, even with sizing parameters (it built an empty object)"""
        from probables import (
            BloomFilter,
            CountingBloomFilter,
            CountMinSketch,
            ExpandingBloomFilter,
            HeavyHitters,
            InitializationError,
            RotatingBloomFilter,
            StreamThreshold,
        )

        missing = "/definitely/not/here.blm"
        cases = [
            lambda: BloomFilter(est_elements=10, false_positive_rate=0.1, filepath=missing),
            lambda: CountingBloomFilter(est_elements=10, false_positive_rate=0.1, filepath=missing),
            lambda: ExpandingBloomFilter(est_elements=10, false_positive_rate=0.1, filepath=missing),
            lambda: RotatingBloomFilter(est_elements=10, false_positive_rate=0.1, filepath=missing),
            lambda: CountMinSketch(width=10, depth=2, filepath=missing),
            lambda: HeavyHitters(num_hitters=5, width=10, depth=2, filepath=missing),
            lambda: StreamThreshold(threshold=5, width=10, depth=2, filepath=missing),
        ]
        for i, make in enumerate(cases):
            with self.subTest(case=i):
                self.assertRaises(InitializationError, make)

    def test_empty_file_or_directory_raises(self):
        """an empty file or a directory raises InitializationError and leaves no file open (ValueError and
        IsADirectoryError, with a leaked handle, before)"""
        import gc
        import warnings

        from probables import (
            BloomFilter,
            CountingBloomFilter,
            CountingCuckooFilter,
            CountMinSketch,
            CuckooFilter,
            ExpandingBloomFilter,
            HyperLogLog,
            HyperLogLogPlusPlus,
            InitializationError,
            RotatingBloomFilter,
        )

        loaders = [
            lambda p: BloomFilter(filepath=p),
            lambda p: CountingBloomFilter(filepath=p),
            lambda p: ExpandingBloomFilter(filepath=p),
            lambda p: RotatingBloomFilter(filepath=p),
            lambda p: CountMinSketch(filepath=p),
            lambda p: HyperLogLog(filepath=p),
            lambda p: HyperLogLogPlusPlus(filepath=p),
            lambda p: CuckooFilter(filepath=p),
            lambda p: CountingCuckooFilter(filepath=p),
        ]
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".bin", delete=DELETE_TEMP_FILES) as fobj:
            for i, load in enumerate(loaders):
                for path in (fobj.name, os.getcwd()):
                    with self.subTest(case=i, path=path), warnings.catch_warnings(record=True) as caught:
                        warnings.simplefilter("always", ResourceWarning)
                        self.assertRaises(InitializationError, load, path)
                        gc.collect()
                        self.assertFalse([w for w in caught if issubclass(w.category, ResourceWarning)])

    def test_mmap_closes_file_when_mapping_fails(self):
        """MMap closes its file if the file cannot be mapped"""
        import gc
        import warnings

        with NamedTemporaryFile(dir=os.getcwd(), suffix=".bin", delete=DELETE_TEMP_FILES) as fobj:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", ResourceWarning)
                self.assertRaises(ValueError, MMap, fobj.name)  # empty files cannot be mapped
                gc.collect()
            self.assertFalse([w for w in caught if issubclass(w.category, ResourceWarning)])


class TestNonFiniteSizes(unittest.TestCase):
    def test_infinite_sizes_raise(self):
        """infinite or NaN sizes and error rates raise InitializationError (OverflowError, ValueError, or a sketch of
        width 0)"""
        from probables import (
            BloomFilter,
            CountingCuckooFilter,
            CountMinSketch,
            CuckooFilter,
            HeavyHitters,
            InitializationError,
            StreamThreshold,
        )

        inf, nan = float("inf"), float("nan")
        cases = {
            "bloom est_elements": lambda: BloomFilter(inf, 0.1),
            "cms width": lambda: CountMinSketch(width=inf, depth=2),
            "cms depth": lambda: CountMinSketch(width=10, depth=inf),
            "cms error_rate": lambda: CountMinSketch(confidence=0.9, error_rate=inf),
            "heavy hitters width": lambda: HeavyHitters(width=inf, depth=2),
            "stream threshold error_rate": lambda: StreamThreshold(confidence=0.9, error_rate=inf),
            "cuckoo capacity": lambda: CuckooFilter(capacity=inf),
            "cuckoo bucket_size": lambda: CuckooFilter(bucket_size=inf),
            "cuckoo max_swaps": lambda: CuckooFilter(max_swaps=inf),
            "counting cuckoo capacity": lambda: CountingCuckooFilter(capacity=inf),
            "cuckoo error_rate inf": lambda: CuckooFilter.init_error_rate(inf),
            "cuckoo error_rate nan": lambda: CuckooFilter.init_error_rate(nan),
            "cuckoo error_rate 0": lambda: CuckooFilter.init_error_rate(0),
        }
        for name, make in cases.items():
            with self.subTest(name):
                self.assertRaises(InitializationError, make)


class TestExports(unittest.TestCase):
    def test_every_exception_is_exported(self):
        """every exception class can be imported from probables and is in __all__"""
        import probables
        from probables import exceptions

        for name, obj in vars(exceptions).items():
            if isinstance(obj, type) and issubclass(obj, Exception):
                self.assertIs(getattr(probables, name, None), obj, name)
                self.assertIn(name, probables.__all__)


class TestProbablesUtilities(unittest.TestCase):
    """test the utilities for pyprobables"""

    def test_is_hex(self):
        """test the is valid hex function"""
        self.assertTrue(is_hex_string("123467890abcdef"))
        self.assertTrue(is_hex_string("123467890ABCDEF"))
        self.assertFalse(is_hex_string("123467890abcdfq"))
        self.assertFalse(is_hex_string("123467890ABCDEFQ"))

    def test_is_valid_file(self):
        """test the is valid file function"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".rbf", delete=DELETE_TEMP_FILES) as fobj:
            self.assertFalse(is_valid_file(None))
            self.assertFalse(is_valid_file("./file_doesnt_exist.txt"))
            with open(fobj.name, "w"):
                pass
            self.assertFalse(is_valid_file(fobj.name))  # empty: no export is empty
            with open(fobj.name, "w") as out:
                out.write("x")
            self.assertTrue(is_valid_file(fobj.name))
            self.assertFalse(is_valid_file(os.getcwd()))  # a directory

    def test_get_x_bits(self):
        """test the get x bits function"""
        for i in range(8):
            res = get_x_bits(i, 4, 2, True)
            self.assertEqual(res, i % 4)
        for i in range(8):
            res = get_x_bits(i, 4, 2, False)
            if i < 4:
                self.assertEqual(res, 0)
            else:
                self.assertEqual(res, 1)

    def test_get_x_bits_large(self):
        """test it on much larger numbers"""
        res = different_hash("this is a test", 1)[0]
        # 1010100101011011100100010101010011110000001010011010000101001011
        tmp1 = get_x_bits(res, 64, 32, True)
        tmp2 = get_x_bits(res, 64, 32, False)
        self.assertEqual(4029260107, tmp1)
        self.assertEqual(2841350484, tmp2)

        tmp1 = get_x_bits(res, 64, 16, True)
        tmp2 = get_x_bits(res, 64, 16, False)
        self.assertEqual(41291, tmp1)
        self.assertEqual(43355, tmp2)

        tmp1 = get_x_bits(res, 64, 8, True)
        tmp2 = get_x_bits(res, 64, 8, False)
        self.assertEqual(75, tmp1)
        self.assertEqual(169, tmp2)

        tmp1 = get_x_bits(res, 64, 4, True)
        tmp2 = get_x_bits(res, 64, 4, False)
        self.assertEqual(11, tmp1)
        self.assertEqual(10, tmp2)

        tmp1 = get_x_bits(res, 64, 2, True)
        tmp2 = get_x_bits(res, 64, 2, False)
        self.assertEqual(3, tmp1)
        self.assertEqual(2, tmp2)

        tmp1 = get_x_bits(res, 64, 1, True)
        tmp2 = get_x_bits(res, 64, 1, False)
        self.assertEqual(1, tmp1)
        self.assertEqual(1, tmp2)

    def test_mmap_functionality(self):
        """test some of the MMap class functionality"""
        data = b"this is a test of the MMap system!"
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".rbf", delete=DELETE_TEMP_FILES) as fobj:
            with open(fobj.name, "wb") as fobj:
                fobj.write(data)
            m = MMap(fobj.name)
            self.assertFalse(m.closed)
            self.assertEqual(data, m.read())
            m.seek(0, os.SEEK_SET)
            self.assertEqual(data[:5], m.read(5))
            self.assertEqual(data[5:], m.read())
            m.close()
            self.assertTrue(m.closed)

    def test_resolve_path(self):
        """test that resolve_path returns correct"""
        p = resolve_path("~")
        self.assertTrue(p.is_absolute())

        with NamedTemporaryFile(dir=os.getcwd(), suffix=".rbf", delete=DELETE_TEMP_FILES) as fobj:
            with open(fobj.name, "w"):
                pass
            p2 = resolve_path(f"./{fobj.name}")
            self.assertTrue(p2.is_absolute())

    def test_bitarray(self):
        """test bit array basic operations"""
        ba = Bitarray(100)

        self.assertEqual(ba.size, 100)
        self.assertEqual(ba.size_bytes, 13)
        for i in range(ba.size_bytes):
            self.assertEqual(0, ba.bitarray[i])

        # test setting bits
        for i in range(33):
            ba.set_bit(i * 3)

        self.assertEqual(
            ba.as_string(),
            "1001001001001001001001001001001001001001001001001001001001001001001001001001001001001001001001001000",
        )
        self.assertEqual(ba.num_bits_set(), 33)
        self.assertTrue(ba.is_bit_set(3))
        self.assertFalse(ba.is_bit_set(4))
        self.assertEqual(ba[0], 1)
        self.assertEqual(ba[1], 0)

        # test clearing bits
        for i in range(33):
            ba.clear_bit(i * 3)

        self.assertEqual(
            ba.as_string(),
            "0000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
        )

        for i in range(33):
            ba.set_bit(i * 3)
        self.assertEqual(
            ba.as_string(),
            "1001001001001001001001001001001001001001001001001001001001001001001001001001001001001001001001001000",
        )

        self.assertEqual(ba[2], 0)
        ba[2] = 1
        self.assertEqual(ba[2], 1)
        ba[2] = 0
        self.assertEqual(ba[2], 0)

        ba.clear()
        self.assertEqual(
            ba.as_string(),
            "0000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
        )

    def test_bitarray_to_bytes(self):
        ba = Bitarray(100)
        for i in range(34):
            ba.set_bit(i * 3)
        b = ba.to_bytes()
        nba = Bitarray.from_bytes(b)
        self.assertEqual(nba.as_string(), ba.as_string())
        for i in range(100):
            self.assertEqual(ba[i], nba[i])
            print(i)
            self.assertEqual(nba[i], 0 if i % 3 != 0 else 1)

    def test_bitarray_from_invalid_bytes(self):
        """bytes that are not a bitarray raise ValueError before allocating (9 bytes allocated 1 GiB)"""
        footer = Bitarray._BITARRAY_FOOTER
        cases = [
            b"\x01\x02",  # shorter than the footer (struct.error)
            footer.pack(0),  # size 0
            b"\x00" + footer.pack(8 * 2**30),  # 1 byte of data for 2**33 bits
            b"\x00" + footer.pack(2**64 - 1),  # MemoryError
            b"\x00" + footer.pack(100),  # 1 byte of data for 100 bits: the object disagreed with itself
            bytes(14) + footer.pack(100),  # one byte too many
        ]
        for data in cases:
            with self.subTest(data=data[:12]):
                self.assertRaises(ValueError, Bitarray.from_bytes, data)
        ba = Bitarray.from_bytes(bytes(13) + footer.pack(100))
        self.assertEqual((100, 13), (ba.size, ba.size_bytes))
        ba.set_bit(99)
        self.assertEqual(1, ba.check_bit(99))

    def test_bitarray_export(self):
        with NamedTemporaryFile() as tmp:
            ba = Bitarray(100)
            for i in range(34):
                ba.set_bit(i * 3)
            ba.export(tmp.name)
            nba = Bitarray.from_bytes(Path(tmp.name).read_bytes())
            self.assertEqual(nba.as_string(), ba.as_string())
            for i in range(100):
                self.assertEqual(ba[i], nba[i])
                print(i)
                self.assertEqual(nba[i], 0 if i % 3 != 0 else 1)

    def test_bitarray_invalid_idx(self):
        """use an invalid type in a jaccard index"""
        self.assertRaises(TypeError, lambda: Bitarray("100"))  # type: ignore
        self.assertRaises(ValueError, lambda: Bitarray(-100))
        ba = Bitarray(10)
        self.assertRaises(IndexError, lambda: ba.set_bit(12))
        self.assertRaises(IndexError, lambda: ba.set_bit(-1))
        self.assertRaises(IndexError, lambda: ba.check_bit(-1))
        self.assertRaises(IndexError, lambda: ba.check_bit(12))
        self.assertRaises(IndexError, lambda: ba.clear_bit(-1))
        self.assertRaises(IndexError, lambda: ba.clear_bit(12))

        self.assertRaises(IndexError, lambda: ba[-1])
        self.assertRaises(IndexError, lambda: ba[12])

        def test_set(idx, val):
            ba[idx] = val

        self.assertRaises(IndexError, lambda: test_set(-1, 0))
        self.assertRaises(IndexError, lambda: test_set(12, 0))
        # set as non-valid bit value
        self.assertRaises(ValueError, lambda: test_set(1, 5))
        self.assertRaises(ValueError, lambda: test_set(12, -1))

    def test_import_without_deprecation_warnings(self):
        """importing probables must not use deprecated APIs (ByteString warns on import in Python 3.15)"""
        code = "import probables, probables.blooms, probables.countminsketch, probables.cuckoo, probables.hyperloglog"
        res = subprocess.run(
            [sys.executable, "-W", "error::DeprecationWarning", "-c", code],
            cwd=str(this_dir.parent),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_frombytes_accepts_bytes_like(self):
        """every frombytes loads from bytes, bytearray, and memoryview (the BytesLike types)"""
        from probables import (  # pylint: disable=import-outside-toplevel
            BloomFilter,
            CountingBloomFilter,
            CountingCuckooFilter,
            CountMeanSketch,
            CountMinSketch,
            CuckooFilter,
            ExpandingBloomFilter,
            HeavyHitters,
            HyperLogLog,
            HyperLogLogPlusPlus,
            RotatingBloomFilter,
            StreamThreshold,
        )

        cases = [
            (BloomFilter(1000, 0.01), {}),
            (CountingBloomFilter(1000, 0.01), {}),
            (ExpandingBloomFilter(1000, 0.01), {}),
            (RotatingBloomFilter(1000, 0.01), {"max_queue_size": 10}),
            (CountMinSketch(width=100, depth=4), {}),
            (CountMeanSketch(width=100, depth=4), {}),
            (HeavyHitters(width=100, depth=4, num_hitters=5), {"num_hitters": 5}),
            (StreamThreshold(width=100, depth=4, threshold=2), {"threshold": 2}),
            (CuckooFilter(capacity=100), {}),
            (CountingCuckooFilter(capacity=100), {}),
            (HyperLogLog(precision=10), {}),
            (HyperLogLogPlusPlus(precision=12), {}),
            (HyperLogLogPlusPlus(precision=12, sparse_enabled=True), {}),
        ]
        for obj, kwargs in cases:
            for key in ("a", "b", "c", "a"):
                obj.add(key)
            data = bytes(obj)
            for convert in (bytes, bytearray, memoryview):
                with self.subTest(cls=type(obj).__name__, type=convert.__name__):
                    loaded = type(obj).frombytes(convert(data), **kwargs)
                    self.assertEqual(bytes(loaded), data)
            # a memoryview of wider items counts items, not bytes (it loaded the wrong bytes or raised)
            for fmt, size in (("b", 1), ("h", 2), ("i", 4), ("Q", 8)):
                if len(data) % size == 0:
                    with self.subTest(cls=type(obj).__name__, format=fmt):
                        loaded = type(obj).frombytes(memoryview(data).cast(fmt), **kwargs)
                        self.assertEqual(bytes(loaded), data)

    def test_deprecated_warns_every_call(self):
        """deprecated warns on every call, names the function, and keeps its name and docstring"""

        class Thing:
            """a class with deprecated members"""

            @deprecated("9.0.0", "use `new` instead")
            def old(self, val):
                """the old way"""
                return val * 2

            @property
            @deprecated("9.0.0")
            def prop(self):
                """an old property"""
                return 5

        thing = Thing()
        for _ in range(2):
            with self.assertWarnsRegex(
                DeprecationWarning, r"Thing\.old is deprecated and will be removed in 9\.0\.0; use `new` instead$"
            ) as ctx:
                self.assertEqual(thing.old(3), 6)
            self.assertEqual(ctx.filename, __file__)  # points at the caller
        with self.assertWarnsRegex(DeprecationWarning, r"Thing\.prop is deprecated and will be removed in 9\.0\.0$"):
            self.assertEqual(thing.prop, 5)
        self.assertEqual(Thing.old.__name__, "old")
        self.assertEqual(Thing.old.__doc__, "the old way")
        self.assertEqual(Thing.prop.__doc__, "an old property")

    def test_fail_after(self):
        """fail_after runs the test before the version and fails it from that version on, including its release
        candidates"""
        calls = []

        @fail_after("0.8.0")
        def check():
            calls.append(1)

        for version in ("0.7.2", "0.7.10", "0.7.99rc1"):
            with mock.patch("probables.__version__", version):
                check()
        self.assertEqual(len(calls), 3)
        for version in ("0.8.0rc1", "0.8.0", "0.8.1", "1.0.0"):
            with mock.patch("probables.__version__", version):
                self.assertRaisesRegex(AssertionError, "must be removed in version 0.8.0", check)
        self.assertEqual(len(calls), 3)
        self.assertEqual(_version_tuple("0.8.0rc1"), (0, 8, 0))
        self.assertEqual(_version_tuple("0.10"), (0, 10))


if __name__ == "__main__":
    unittest.main()
