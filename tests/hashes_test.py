#!/usr/bin/env python3
"""Unittest class"""

import hashlib
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))

from probables import BloomFilter, CountMinSketch  # noqa: E402
from probables.constants import UINT64_T_MAX  # noqa: E402
from probables.hashes import (  # noqa: E402
    default_blake2b,
    default_fnv_1a,
    default_md5,
    default_sha256,
    fnv_1a,
    fnv_1a_32,
    hash_with_depth_bytes,
    hash_with_depth_int,
    hll_hash64,
)


class TestHashes(unittest.TestCase):
    """Test the different hash algorithms"""

    def test_default_fnv_1a(self):
        """test default fnv-1a algorithm"""
        this_is_a_test = [
            4040040117721899264,
            3916497180155386777,
            468410530588793106,
            13781401791305604595,
            321382271269641900,
        ]
        this_is_also = [
            7925790280716546811,
            13347851945403505568,
            17775584719969392601,
            10279404995231728046,
            13802534855964835503,
        ]
        hashes = default_fnv_1a("this is a test", 5)
        self.assertEqual(hashes, this_is_a_test)
        hashes = default_fnv_1a("this is also a test", 5)
        self.assertEqual(hashes, this_is_also)

    def test_default_fnv_1a_matches_seeded_fnv_1a(self):
        """default_fnv_1a hashes every seed in one pass; each must equal fnv_1a with that seed"""
        keys = ["", "a", "this is a test", "ünïcødé ✓ 漢字", "\U0010ffff" * 3, "x" * 500]
        keys += [b"", b"\x00", b"\x00\xff" * 40, bytearray(b"bytearray key")]
        for key in keys:
            for depth in (1, 2, 3, 7, 20, 64):
                self.assertEqual(default_fnv_1a(key, depth), [fnv_1a(key, i) for i in range(depth)], (key, depth))

    def test_text_hashes_as_utf8_bytes(self):
        """text hashes the same as its UTF-8 bytes (it hashed code points, unlike the C libraries)"""
        from probables.hashes import fnv_1a_32

        for key in ("é", "café", "ünïcødé ✓ 漢字", "plain ascii"):
            with self.subTest(key=key):
                data = key.encode("utf-8")
                self.assertEqual(fnv_1a(key), fnv_1a(data))
                self.assertEqual(fnv_1a(key, 3), fnv_1a(data, 3))
                self.assertEqual(fnv_1a_32(key), fnv_1a_32(data))
                self.assertEqual(default_fnv_1a(key, 5), default_fnv_1a(data, 5))
        self.assertIsInstance(fnv_1a("\udcff"), int)  # a lone surrogate still hashes

    def test_default_fnv_1a_depth_twelve(self):
        """pin larger depths, unicode, and bytes; the unicode values come from the C bloom library's
        hashing loop run on the UTF-8 bytes, so Python and C agree"""
        self.assertEqual(default_fnv_1a("", 12), [14695981039346656037 + 31 * i for i in range(12)])
        self.assertEqual(
            default_fnv_1a("ünïcødé ✓ 漢字", 12),
            [
                1049975634308769106,
                17103553069389791375,
                7083487737984436912,
                3965419418300700085,
                17956211332481901550,
                7093480174089494539,
                14887447066005698828,
                4380816915695871905,
                7406472519830905450,
                1248508258518943687,
                6889389424553377832,
                8635936968976225421,
            ],
        )
        self.assertEqual(
            default_fnv_1a(b"\x00\xff" * 4, 12),
            [
                2683268725573467957,
                11427859403688565044,
                1725143058140466483,
                5339360078008635698,
                14083950756123732785,
                4381234410575634224,
                1238832654098137903,
                16740042108558900526,
                7037888712964445997,
                3894924006533305644,
                949952337238160683,
                9693980065399613738,
            ],
        )

    def test_default_fnv_1a_no_depth(self):
        """a depth of zero returns no hashes; a negative depth is an error"""
        self.assertEqual(default_fnv_1a("test", 0), [])
        self.assertRaises(ValueError, default_fnv_1a, "test", -1)

    def test_default_hash_colision(self):
        """test when different strings start with the same hash value (issue 62)"""
        h1 = default_fnv_1a("gMPflVXtwGDXbIhP73TX", 5)
        h2 = default_fnv_1a("LtHf1prlU1bCeYZEdqWf", 5)

        self.assertEqual(h1[0], h2[0])  # these should match
        for i in range(1, 5):
            self.assertNotEqual(h1[i], h2[i])

    def test_fnv_1a_32(self):
        """test fnv_1a 32 bit hash"""
        hash = fnv_1a_32("this is a test", 0)
        self.assertEqual(hash, 2139996864)
        hash = fnv_1a_32("this is also a test", 0)
        self.assertEqual(hash, 1462718619)

    def test_default_md5(self):
        """test default md5 algorithm"""
        this_is_a_test = [
            12174049463882854484,
            10455450501617390806,
            3838261292881602234,
            12102952520950148619,
            12126605867972429202,
        ]
        this_is_also = [
            8938037604889355346,
            9361632593818981393,
            15781121455678786382,
            5600686735535066561,
            1353473153840687523,
        ]
        hashes = default_md5("this is a test", 5)
        self.assertEqual(hashes, this_is_a_test)
        hashes = default_md5("this is also a test", 5)
        self.assertEqual(hashes, this_is_also)

    def test_default_sha256(self):
        """test default sha256 algorithm"""
        this_is_a_test = [
            10244166640140130606,
            5650905005272240665,
            14215057275609328422,
            5952353080197385534,
            4990779931033217093,
        ]
        this_is_also = [
            4140421647067018332,
            9306548247555387104,
            5672713771950536751,
            8501641957786831066,
            15146689942378126332,
        ]
        hashes = default_sha256("this is a test", 5)
        self.assertEqual(hashes, this_is_a_test)
        hashes = default_sha256("this is also a test", 5)
        self.assertEqual(hashes, this_is_also)

    def test_default_blake2b(self):
        """test default blake2b algorithm; the values match the C libraries' README example"""
        this_is_a_test = [
            10029829589003969889,
            99492608297016745,
            5259751117920954639,
            12055735070376559741,
            14513453923681688613,
            14169070774453609878,
            5164414040052931798,
            17950792971090123911,
            2829887589672200917,  # from the second digest
        ]
        self.assertEqual(default_blake2b("this is a test", 9), this_is_a_test)
        self.assertEqual(default_blake2b(b"this is a test", 9), this_is_a_test)
        self.assertEqual(default_blake2b("this is a test"), this_is_a_test[:1])
        self.assertEqual(default_blake2b("this is a test", 0), [])
        self.assertEqual(default_blake2b("é", 3), default_blake2b("é".encode(), 3))
        self.assertEqual(default_blake2b("\udcff", 3), default_blake2b(b"\xed\xb3\xbf", 3))  # lone surrogate
        self.assertEqual(len(default_blake2b("this is a test", 17)), 17)
        self.assertRaises(ValueError, lambda: default_blake2b("this is a test", -1))

    def test_default_blake2b_in_structures(self):
        """default_blake2b works as the hash function of a Bloom filter and a Count-Min Sketch"""
        blm = BloomFilter(est_elements=100, false_positive_rate=0.01, hash_function=default_blake2b)
        blm.add("this is a test")
        self.assertTrue(blm.check("this is a test"))
        self.assertFalse(blm.check("this is not a test"))
        cms = CountMinSketch(width=1000, depth=9, hash_function=default_blake2b)
        cms.add("this is a test", 3)
        self.assertEqual(cms.check("this is a test"), 3)

    def test_hash_bytes_decorator(self):
        """test making bytes hashing strategy with decorator"""
        results = [
            1164302962920061,
            16735493734761467723,
            18150279091576190542,
            9861778148718857663,
            14008040072978383620,
        ]

        @hash_with_depth_bytes
        def my_hash(key, depth=1):
            """my hash function"""
            return hashlib.sha512(key).digest()

        self.assertEqual(my_hash("this is a test", 5), results)
        res = my_hash("this is a test", 1)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0], results[0])

    def test_hash_bytes_byte_order(self):
        """digest-based hashes read the digest little-endian, whatever the host's byte order"""
        digest = hashlib.sha256(b"this is a test").digest()
        expected = [int.from_bytes(digest[:8], "little"), int.from_bytes(hashlib.sha256(digest).digest()[:8], "little")]

        def big_endian_unpack(fmt, buffer):
            """struct.unpack as it behaves on a big-endian host"""
            return struct.unpack(fmt if fmt[0] in "<>!" else ">" + fmt.lstrip("@="), buffer)

        self.assertEqual(default_sha256("this is a test", 2), expected)
        with mock.patch("probables.hashes.unpack", big_endian_unpack):
            self.assertEqual(default_sha256("this is a test", 2), expected)

    def test_decorated_hashes_match_other_hashes(self):
        """digest-based hashes encode text and check depth like default_fnv_1a and default_blake2b"""
        for func in (default_md5, default_sha256):
            self.assertEqual(func("\udcff", 2), func(b"\xed\xb3\xbf", 2))  # lone surrogate, as in fnv_1a
            self.assertEqual(func("é", 2), func("é".encode(), 2))
            self.assertEqual([], func("test", 0))
            self.assertRaises(ValueError, lambda f=func: f("test", -1))

        @hash_with_depth_int
        def int_hash(key, depth=1):
            return fnv_1a(key, depth)

        self.assertEqual([], int_hash("test", 0))  # returned one hash
        self.assertEqual(1, len(int_hash("test", 1)))
        self.assertRaises(ValueError, lambda: int_hash("test", -1))

    def test_hash_ints_decorator(self):
        """test making int hashing strategy with decorator"""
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

        self.assertEqual(my_hash("this is a test", 5), results)
        res = my_hash("this is a test", 1)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0], results[0])

    def test_default_fnv_1a_bytes(self):
        """test default fnv-1a algorithm"""
        this_is_a_test = [
            4040040117721899264,
            3916497180155386777,
            468410530588793106,
            13781401791305604595,
            321382271269641900,
        ]
        this_is_also = [
            7925790280716546811,
            13347851945403505568,
            17775584719969392601,
            10279404995231728046,
            13802534855964835503,
        ]
        hashes = default_fnv_1a(b"this is a test", 5)
        self.assertEqual(hashes, this_is_a_test)
        hashes = default_fnv_1a(b"this is also a test", 5)
        self.assertEqual(hashes, this_is_also)

    def test_default_md5_bytes(self):
        """test default md5 algorithm using bytes"""
        this_is_a_test = [
            12174049463882854484,
            10455450501617390806,
            3838261292881602234,
            12102952520950148619,
            12126605867972429202,
        ]
        this_is_also = [
            8938037604889355346,
            9361632593818981393,
            15781121455678786382,
            5600686735535066561,
            1353473153840687523,
        ]
        hashes = default_md5(b"this is a test", 5)
        self.assertEqual(hashes, this_is_a_test)
        hashes = default_md5(b"this is also a test", 5)
        self.assertEqual(hashes, this_is_also)

    def test_default_sha256_bytes(self):
        """test default sha256 algorithm using bytes"""
        this_is_a_test = [
            10244166640140130606,
            5650905005272240665,
            14215057275609328422,
            5952353080197385534,
            4990779931033217093,
        ]
        this_is_also = [
            4140421647067018332,
            9306548247555387104,
            5672713771950536751,
            8501641957786831066,
            15146689942378126332,
        ]
        hashes = default_sha256(b"this is a test", 5)
        self.assertEqual(hashes, this_is_a_test)
        hashes = default_sha256(b"this is also a test", 5)
        self.assertEqual(hashes, this_is_also)

    def test_hll_hash64(self):
        """test deterministic non-cryptographic hll hash"""
        hash1 = hll_hash64("this is a test", 0)
        hash2 = hll_hash64("this is a test", 1)
        self.assertNotEqual(hash1, hash2)
        self.assertEqual(hash1, hll_hash64("this is a test", 0))
        self.assertEqual(hash1, hll_hash64(b"this is a test", 0))


if __name__ == "__main__":
    unittest.main()
