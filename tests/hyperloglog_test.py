#!/usr/bin/env python3
"""Unittest class"""

import math
import os
import sys
import unittest
from hashlib import sha1
from io import BytesIO
from pathlib import Path
from random import Random
from struct import Struct

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))

from probables import HyperLogLog, HyperLogLogPlusPlus  # noqa: E402
from probables.exceptions import InitializationError, SimilarityError  # noqa: E402
from probables.hashes import fnv_1a, fnv_1a_32  # noqa: E402
from tests.utilities import NamedTemporaryFile  # noqa: E402

DELETE_TEMP_FILES = True


class TestHyperLogLog(unittest.TestCase):
    """Test the HyperLogLog implementation"""

    def test_hll_init(self):
        """Test HyperLogLog initialization"""
        hll = HyperLogLog()
        self.assertEqual(hll.precision, 14)
        self.assertEqual(hll.number_registers, 16384)
        self.assertAlmostEqual(hll.error_rate, 0.008125, places=6)
        self.assertEqual(hll.elements_added, 0)
        self.assertEqual(hll.cardinality(), 0)

    def test_hll_init_error(self):
        """Test HyperLogLog initialization errors"""
        self.assertRaises(InitializationError, lambda: HyperLogLog(precision=3))

    def test_hll_init_error_msg(self):
        """Test HyperLogLog initialization error message"""
        try:
            HyperLogLog(precision=21)
        except InitializationError as ex:
            self.assertEqual(str(ex), "HyperLogLog: precision must be between 4 and 20")
        else:
            self.assertEqual(True, False)

    def test_hll_precision_boundaries(self):
        """Test precision lower and upper bounds"""
        lower = HyperLogLog(precision=4)
        upper = HyperLogLog(precision=20)
        self.assertEqual(lower.precision, 4)
        self.assertEqual(upper.precision, 20)

    def test_hll_init_invalid_file(self):
        """Test initialization error for invalid filepath"""
        self.assertRaises(InitializationError, lambda: HyperLogLog(filepath="/tmp/does-not-exist.hll"))

    def test_hll_add_duplicates(self):
        """Test duplicate additions do not inflate the estimate"""
        hll = HyperLogLog(precision=10)
        hll.add("this is a test")
        hll.add("this is a test")
        hll.add("this is a test")

        self.assertEqual(hll.elements_added, 3)
        self.assertEqual(hll.cardinality(), 1)
        self.assertEqual(len(hll), 1)

    def test_hll_cardinality(self):
        """Test approximate cardinality estimation"""
        hll = HyperLogLog(precision=10)
        for i in range(1000):
            hll.add(str(i))

        self.assertEqual(hll.elements_added, 1000)
        self.assertGreaterEqual(hll.cardinality(), 900)
        self.assertLessEqual(hll.cardinality(), 1100)

    def test_hll_clear(self):
        """Test clearing the sketch"""
        hll = HyperLogLog(precision=10)
        for i in range(100):
            hll.add(str(i))

        self.assertGreater(hll.cardinality(), 0)
        hll.clear()
        self.assertEqual(hll.elements_added, 0)
        self.assertEqual(hll.cardinality(), 0)

    def test_hll_merge(self):
        """Test merging two HyperLogLogs"""
        first = HyperLogLog(precision=10)
        second = HyperLogLog(precision=10)

        for i in range(500):
            first.add(str(i))
        for i in range(500, 1000):
            second.add(str(i))

        first.merge(second)
        self.assertEqual(first.elements_added, 1000)
        self.assertGreaterEqual(first.cardinality(), 900)
        self.assertLessEqual(first.cardinality(), 1100)

    def test_hll_precision_must_be_an_integer(self):
        """a precision that is not an integer raises InitializationError (it raised an unrelated TypeError)"""
        from probables import HyperLogLogPlusPlus

        for cls in (HyperLogLog, HyperLogLogPlusPlus):
            for precision in (14.0, "a", None, True):
                with self.subTest(cls=cls.__name__, precision=precision):
                    self.assertRaises(InitializationError, cls, precision=precision)

    def test_hll_merge_error(self):
        """Test HyperLogLog merge errors"""
        first = HyperLogLog(precision=10)
        second = HyperLogLog(precision=12)
        self.assertRaises(SimilarityError, lambda: first.merge(second))
        self.assertRaises(TypeError, lambda: first.merge(object()))  # was AttributeError

    def test_hll_custom_hash_option(self):
        """Test providing a custom hash function"""

        def custom_hash(key, seed=0):
            data = key if isinstance(key, bytes) else key.encode("utf-8")
            digest = sha1(seed.to_bytes(8, byteorder="big", signed=False) + data).digest()
            return int.from_bytes(digest[:8], byteorder="big", signed=False)

        default_hll = HyperLogLog(precision=10)
        custom_hll = HyperLogLog(precision=10, hash_function=custom_hash)

        for i in range(1000):
            val = str(i)
            default_hll.add(val)
            custom_hll.add(val)

        self.assertGreaterEqual(custom_hll.cardinality(), 900)
        self.assertLessEqual(custom_hll.cardinality(), 1100)
        self.assertRaises(SimilarityError, lambda: default_hll.merge(custom_hll))

    def test_hll_merge_compatibility_custom_hash(self):
        """Test merge succeeds with matching custom hash functions"""

        def custom_hash(key, seed=0):
            data = key if isinstance(key, bytes) else key.encode("utf-8")
            digest = sha1(seed.to_bytes(8, byteorder="big", signed=False) + data).digest()
            return int.from_bytes(digest[:8], byteorder="big", signed=False)

        first = HyperLogLog(precision=10, hash_function=custom_hash)
        second = HyperLogLog(precision=10, hash_function=custom_hash)
        for i in range(500):
            first.add(str(i))
        for i in range(500, 1000):
            second.add(str(i))

        first.merge(second)
        self.assertGreaterEqual(first.cardinality(), 900)
        self.assertLessEqual(first.cardinality(), 1100)

    def test_hll_frombytes(self):
        """Test loading a HyperLogLog from bytes"""
        hll = HyperLogLog(precision=10)
        for i in range(1000):
            hll.add(str(i))

        hll2 = HyperLogLog.frombytes(bytes(hll))
        self.assertEqual(bytes(hll2), bytes(hll))
        self.assertEqual(hll2.precision, 10)
        self.assertEqual(hll2.elements_added, 1000)
        self.assertEqual(hll2.cardinality(), hll.cardinality())

    def test_hll_frombytes_malformed(self):
        """Test loading malformed HyperLogLog bytes"""
        self.assertRaises(InitializationError, lambda: HyperLogLog.frombytes(b""))
        self.assertRaises(InitializationError, lambda: HyperLogLog.frombytes(b"\x01\x02\x03"))

    def test_hll_frombytes_corrupted_precision(self):
        """Test loading bytes with invalid precision value"""
        hll = HyperLogLog(precision=10)
        data = bytes(hll)
        footer = Struct("<IQ")
        corrupt = data[: -footer.size] + footer.pack(2, 0)
        self.assertRaises(InitializationError, lambda: HyperLogLog.frombytes(corrupt))

    def test_hll_frombytes_register_length_mismatch(self):
        """Test loading bytes where register count does not match precision"""
        hll = HyperLogLog(precision=10)
        data = bytes(hll)
        footer = Struct("<IQ")
        precision, elements = footer.unpack(data[-footer.size :])
        broken = data[:-1]  # remove one register byte
        broken = broken[: -footer.size] + footer.pack(precision, elements)
        self.assertRaises(InitializationError, lambda: HyperLogLog.frombytes(broken))

    def test_hll_serialization_uses_standard_little_endian_fields(self):
        """Streams use standard little-endian fields without native alignment."""
        hll = HyperLogLog(precision=10)
        for value in range(50):
            hll.add(str(value))

        header = Struct("<4sB")
        footer = Struct("<IQ")
        data = bytes(hll)
        self.assertEqual(len(data), header.size + hll.number_registers + footer.size)
        self.assertEqual(data[: header.size], header.pack(b"PHLL", 1))
        self.assertEqual(data[header.size : -footer.size], hll._registers.tobytes())
        self.assertEqual(data[-footer.size :], footer.pack(hll.precision, hll.elements_added))

    def test_hll_rejects_invalid_serialized_registers(self):
        """Reject impossible ranks and register state inconsistent with element count."""
        header = Struct("<4sB").pack(b"PHLL", 1)
        footer = Struct("<IQ")
        hll = HyperLogLog(precision=4)
        invalid_rank = bytearray(hll._registers.tobytes())
        invalid_rank[0] = 62
        self.assertRaises(
            InitializationError,
            lambda: HyperLogLog.frombytes(header + bytes(invalid_rank) + footer.pack(4, 1)),
        )

        occupied_without_elements = bytearray(hll._registers.tobytes())
        occupied_without_elements[0] = 1
        self.assertRaises(
            InitializationError,
            lambda: HyperLogLog.frombytes(header + bytes(occupied_without_elements) + footer.pack(4, 0)),
        )

    def test_hll_rejects_missing_or_unknown_header(self):
        """Reject data without the magic, with an unknown version, or in the HyperLogLog++ format."""
        hll = HyperLogLog(precision=4)
        hll.add("item")
        data = bytes(hll)
        without_header = data[5:]  # the layout before the header was added
        wrong_magic = b"XHLL" + data[4:]
        future_version = data[:4] + b"\x02" + data[5:]
        hllpp = HyperLogLogPlusPlus(precision=4)
        hllpp.add("item")
        for bad in (without_header, wrong_magic, future_version, bytes(hllpp)):
            self.assertRaises(InitializationError, HyperLogLog.frombytes, bad)
        self.assertRaises(InitializationError, HyperLogLogPlusPlus.frombytes, data)
        self.assertEqual(1, HyperLogLog.frombytes(data).cardinality())

    def test_hll_export_load(self):
        """Test exporting and loading a HyperLogLog from file"""
        with NamedTemporaryFile(dir=os.getcwd(), suffix=".hll", delete=DELETE_TEMP_FILES) as fobj:
            hll = HyperLogLog(precision=10)
            for i in range(1000):
                hll.add(str(i))
            hll.export(fobj.name)

            hll2 = HyperLogLog(filepath=fobj.name)
            self.assertEqual(hll2.precision, 10)
            self.assertEqual(hll2.elements_added, 1000)
            self.assertEqual(bytes(hll2), bytes(hll))

    def test_hll_export_import_file_object(self):
        """Test exporting to an IO object and loading through frombytes"""
        hll = HyperLogLog(precision=10)
        for i in range(500):
            hll.add(str(i))

        fobj = BytesIO()
        hll.export(fobj)
        hll2 = HyperLogLog.frombytes(fobj.getvalue())
        self.assertEqual(bytes(hll), bytes(hll2))

    def test_hll_add_alt_normalization(self):
        """Test add_alt with negative and oversized hash values"""
        hll_neg = HyperLogLog(precision=10)
        hll_masked_neg = HyperLogLog(precision=10)
        hll_neg.add_alt(-1)
        hll_masked_neg.add_alt((1 << 64) - 1)
        self.assertEqual(bytes(hll_neg), bytes(hll_masked_neg))

        hll_big = HyperLogLog(precision=10)
        hll_masked_big = HyperLogLog(precision=10)
        hll_big.add_alt((1 << 80) + 123)
        hll_masked_big.add_alt(123)
        self.assertEqual(bytes(hll_big), bytes(hll_masked_big))

    def test_hll_rank_all_zero_suffix(self):
        """Test rank behavior when remaining hash bits are all zero"""
        precision = 10
        hll = HyperLogLog(precision=precision)
        width = 64 - precision
        idx = 42
        hll.add_alt(idx << width)
        self.assertEqual(hll._registers[idx], width + 1)

    def test_hll_small_range_correction(self):
        """Test small-range linear-counting branch"""
        hll = HyperLogLog(precision=4)
        hll._registers[0] = 1
        estimate = hll.estimate()
        expected = hll.number_registers * math.log(hll.number_registers / (hll.number_registers - 1))
        self.assertAlmostEqual(estimate, expected, places=12)

    def test_hll_large_range_correction(self):
        """Test large-range correction branch handles extreme synthetic state"""
        hll = HyperLogLog(precision=4)
        for idx in range(hll.number_registers):
            hll._registers[idx] = 255

        estimate = hll.estimate()
        self.assertTrue(math.isfinite(estimate))
        self.assertLessEqual(estimate, float(1 << 64))

    def test_hll_merge_associative_commutative(self):
        """Test merge operation associativity and commutativity"""
        a = HyperLogLog(precision=10)
        b = HyperLogLog(precision=10)
        c = HyperLogLog(precision=10)

        for i in range(0, 400):
            a.add(str(i))
        for i in range(300, 700):
            b.add(str(i))
        for i in range(600, 1000):
            c.add(str(i))

        ab = HyperLogLog.frombytes(bytes(a))
        ab.merge(b)
        ba = HyperLogLog.frombytes(bytes(b))
        ba.merge(a)
        self.assertEqual(ab.cardinality(), ba.cardinality())

        left = HyperLogLog.frombytes(bytes(a))
        left.merge(b)
        left.merge(c)

        right = HyperLogLog.frombytes(bytes(b))
        right.merge(c)
        right2 = HyperLogLog.frombytes(bytes(a))
        right2.merge(right)

        self.assertEqual(left.cardinality(), right2.cardinality())

    def test_hll_merge_after_clear(self):
        """Test merge behavior after one sketch is cleared"""
        first = HyperLogLog(precision=10)
        second = HyperLogLog(precision=10)
        for i in range(1000):
            first.add(str(i))
            second.add(str(i))

        first.clear()
        first.merge(second)
        self.assertEqual(first.cardinality(), second.cardinality())

    def test_hll_error_rate_empirical_sweep(self):
        """Test empirical error across precisions and cardinalities"""
        scenarios = [(6, 300), (8, 1000), (10, 3000)]
        for precision, cardinality in scenarios:
            hll = HyperLogLog(precision=precision)
            for i in range(cardinality):
                hll.add(str(i))
            est = hll.estimate()
            rel_err = abs(est - cardinality) / cardinality
            # Allow a generous envelope to avoid flaky failures while still catching regressions.
            self.assertLessEqual(rel_err, min(0.35, (3.0 * hll.error_rate) + 0.1))

    def test_hll_error_rate_multiple_seeds(self):
        """Check error across deterministic hash streams and cardinality regimes."""
        for precision, cardinality in ((6, 300), (8, 1000), (10, 3000)):
            for seed in (11, 23, 47):
                rng = Random(seed)
                hll = HyperLogLog(precision=precision)
                for _ in range(cardinality):
                    hll.add_alt(rng.getrandbits(64))
                relative_error = abs(hll.estimate() - cardinality) / cardinality
                self.assertLessEqual(relative_error, min(0.35, (3.0 * hll.error_rate) + 0.1))

    def test_hll_32_bit_hash(self):
        """a 32-bit hash function still spreads elements over the registers (estimated 1 for 10000)"""
        hll = HyperLogLog(precision=14, hash_function=fnv_1a_32)
        for i in range(10000):
            hll.add(str(i))
        self.assertLess(abs(hll.estimate() - 10000) / 10000, 0.03)

    def test_hll_custom_64_bit_hash(self):
        """a 64-bit custom hash is mixed before use and still estimates well"""
        hll = HyperLogLog(precision=14, hash_function=fnv_1a)
        for i in range(10000):
            hll.add(str(i))
        self.assertLess(abs(hll.estimate() - 10000) / 10000, 0.03)

    def test_hll_raw_estimate_matches_direct_sum(self):
        """the table-based register sum equals summing 2^-rank directly"""
        rng = Random(9)
        for precision in (4, 10, 14):
            hll = HyperLogLog(precision=precision)
            for _ in range(rng.randrange(1, 50 * hll.number_registers)):
                hll.add_alt(rng.getrandbits(64))
            hll._registers[0] = 64 - precision + 1  # include the largest possible rank
            direct = math.fsum(2.0**-register for register in hll._registers)
            self.assertAlmostEqual(hll._alpha_mm() / direct, hll._raw_estimate(), delta=1e-9 * hll._raw_estimate())
            self.assertEqual(list(hll._registers).count(0), hll._zero_registers())

    def test_hll_str(self):
        """the string representation lists the settings and the estimate"""
        hll = HyperLogLog(precision=10)
        for i in range(100):
            hll.add(str(i))
        expected = (
            "HyperLogLog:\n"
            "\tPrecision: 10\n"
            "\tNumber Registers: 1024\n"
            f"\tError Rate: {1.04 / math.sqrt(1024)}\n"
            "\tElements Added: 100\n"
            f"\tCardinality: {hll.cardinality()}"
        )
        self.assertEqual(expected, str(hll))

    def test_hll_small_precision_constants(self):
        """precisions 4 to 6 use the fixed alpha constants from the HyperLogLog paper"""
        for precision, alpha in ((4, 0.673), (5, 0.697), (6, 0.709)):
            hll = HyperLogLog(precision=precision)
            registers = hll.number_registers
            self.assertAlmostEqual(alpha * registers * registers, hll._alpha_mm())
            for i in range(registers):
                hll.add(str(i))
            self.assertLess(abs(hll.cardinality() - registers) / registers, 0.5)


class TestHyperLogLogMergeAndLimits(unittest.TestCase):
    """merge compares the hashes the registers come from; estimates stay within 64 bits"""

    def test_merge_compares_mixed_hashes(self):
        """a wrapper around the default hash is mixed again, so it must not merge (the count doubled)"""
        from probables.hashes import hll_hash64

        def wrapped(key, seed=0):
            return hll_hash64(key, seed)

        for cls in (HyperLogLog, HyperLogLogPlusPlus):
            with self.subTest(cls=cls.__name__):
                default, other = cls(precision=10), cls(precision=10, hash_function=wrapped)
                for i in range(2000):
                    default.add(f"k{i}")
                    other.add(f"k{i}")
                self.assertRaises(SimilarityError, default.merge, other)

    def test_merge_accepts_hash_with_same_registers(self):
        """fnv_1a gives the same registers as the default hash, so the two merge (they were refused)"""
        for cls in (HyperLogLog, HyperLogLogPlusPlus):
            with self.subTest(cls=cls.__name__):
                default, other = cls(precision=10), cls(precision=10, hash_function=fnv_1a)
                for i in range(2000):
                    default.add(f"k{i}")
                    other.add(f"k{i}")
                before = default.cardinality()
                default.merge(other)
                self.assertEqual(before, default.cardinality())  # the same keys: nothing new

    def test_saturated_cardinality_is_capped(self):
        """a sketch with every register at its largest rank reports at most UINT64_T_MAX (it reported 2**64)"""
        from probables.constants import UINT64_T_MAX

        for cls in (HyperLogLog, HyperLogLogPlusPlus):
            with self.subTest(cls=cls.__name__):
                hll = cls(precision=4)
                for idx in range(hll.number_registers):
                    hll.add_alt(idx << (64 - hll.precision))  # no other bits set: the largest rank
                self.assertEqual(UINT64_T_MAX, hll.cardinality())
                self.assertEqual(UINT64_T_MAX, cls.frombytes(bytes(hll)).cardinality())
