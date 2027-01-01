"""Unittest for exporting, importing, and the on-disk versions of the quotient filters"""

import os
import random
import struct
import sys
import unittest
from collections import Counter
from io import BytesIO
from pathlib import Path

this_dir = Path(__file__).parent
sys.path.insert(0, str(this_dir))
sys.path.insert(0, str(this_dir.parent))

from probables import (  # noqa: E402
    CountingQuotientFilter,
    CountingQuotientFilterOnDisk,
    QuotientFilter,
    QuotientFilterOnDisk,
)
from probables.exceptions import InitializationError, NotSupportedError, QuotientFilterError  # noqa: E402
from probables.quotientfilter._slots import Slots, layout  # noqa: E402
from tests.utilities import NamedTemporaryFile  # noqa: E402

HEADER = struct.Struct("<4sBBBBQQQd")


def build(cls, n=300, quotient=10, **kwargs):
    """A filter with n elements; the counting filter gets counts from 1 to 5"""
    flt = cls(quotient, **kwargs)
    for i in range(n):
        if cls is CountingQuotientFilter:
            flt.add(str(i), i % 5 + 1)
        else:
            flt.add(str(i))
    return flt


def same(testcase, a, b):
    """Check two filters hold the same elements and settings"""
    testcase.assertEqual(a.get_hashes(), b.get_hashes())
    testcase.assertEqual(
        (a.quotient, a.elements_added, a.auto_expand, a.max_load_factor),
        (b.quotient, b.elements_added, b.auto_expand, b.max_load_factor),
    )
    testcase.assertTrue(b.validate_metadata())


class TestExport(unittest.TestCase):
    """Export and import, for both quotient filters"""

    def test_round_trip(self):
        """a filter exported to a path, a file object, or bytes loads back the same"""
        for cls in (QuotientFilter, CountingQuotientFilter):
            with self.subTest(cls=cls.__name__):
                flt = build(cls, auto_expand=False)
                flt.max_load_factor = 0.7
                with NamedTemporaryFile(dir=os.getcwd(), suffix=".qf") as fobj:
                    flt.export(fobj.name)
                    same(self, flt, cls(filepath=fobj.name))
                    same(self, flt, cls(filepath=Path(fobj.name)))
                with BytesIO() as stream:
                    flt.export(stream)
                    data = stream.getvalue()
                self.assertEqual(data, bytes(flt))
                for b in (data, bytearray(data), memoryview(data)):
                    same(self, flt, cls.frombytes(b))

                loaded = cls.frombytes(data)
                loaded.add("a new element")  # it is usable after loading
                self.assertTrue(loaded.check("a new element"))
                self.assertTrue(loaded.validate_metadata())

    def test_counting_round_trip_keeps_counts(self):
        """the counts and the unique and slot totals load back"""
        cqf = build(CountingQuotientFilter)
        loaded = CountingQuotientFilter.frombytes(bytes(cqf))
        self.assertEqual((loaded.unique_elements, loaded.slots_used), (cqf.unique_elements, cqf.slots_used))
        self.assertEqual(loaded.check("7"), 3)

    def test_export_is_deterministic(self):
        """the same elements export to the same bytes, whatever order they were added in"""
        for cls in (QuotientFilter, CountingQuotientFilter):
            with self.subTest(cls=cls.__name__):
                keys = [str(i) for i in range(500)]
                first, second = cls(10), cls(10)
                for key in keys:
                    first.add(key)
                random.Random(1).shuffle(keys)
                for key in keys:
                    second.add(key)
                self.assertEqual(bytes(first), bytes(second))

    def test_export_size(self):
        """an export is a 40-byte header and the slots: the remainder plus 2.25 bits per slot"""
        for cls, quotient in ((QuotientFilter, 3), (QuotientFilter, 12), (CountingQuotientFilter, 16)):
            flt = cls(quotient)
            self.assertEqual(len(bytes(flt)), HEADER.size + layout(quotient, 32 - quotient)[1])
            same(self, flt, cls.frombytes(bytes(flt)))  # empty

    def test_invalid_exports(self):
        """anything that is not a valid export raises InitializationError"""
        qf_data = bytes(build(QuotientFilter, n=50, quotient=8))
        cqf_data = bytes(build(CountingQuotientFilter, n=50, quotient=8))

        def with_header(data, **changes):
            fields = dict(
                zip(
                    ("magic", "version", "q", "r", "flags", "a", "b", "c", "load"),
                    HEADER.unpack_from(data),
                    strict=True,
                )
            )
            fields.update(changes)
            return HEADER.pack(*fields.values()) + data[HEADER.size :]

        runs_end = HEADER.size + 8 * layout(8, 24)[0]  # the start of the runends words
        cases = {
            "empty": b"",
            "short": qf_data[:10],
            "magic": with_header(qf_data, magic=b"NOPE"),
            "counting export": cqf_data,
            "version": with_header(qf_data, version=2),
            "quotient": with_header(qf_data, q=2),
            "remainder": with_header(qf_data, r=23),
            "flags": with_header(qf_data, flags=2),
            "load factor": with_header(qf_data, load=1.5),
            "tiny load factor": with_header(qf_data, load=1e-300),  # would expand to the largest size on an add
            "truncated": qf_data[:-1],
            "padded": qf_data + b"\x00",
            "counts": with_header(qf_data, b=7),
            "too many elements": with_header(qf_data, a=257, b=257, c=257),
            "slots": qf_data[:runs_end] + bytes([qf_data[runs_end] ^ 0xFF]) + qf_data[runs_end + 1 :],
        }
        for name, data in cases.items():
            with self.subTest(case=name):
                self.assertRaises(InitializationError, QuotientFilter.frombytes, data)

        self.assertRaises(InitializationError, CountingQuotientFilter.frombytes, qf_data)
        self.assertRaises(InitializationError, CountingQuotientFilter.frombytes, with_header(cqf_data, b=10**6))
        self.assertRaises(InitializationError, CountingQuotientFilter.frombytes, with_header(cqf_data, q=31, r=1))
        self.assertRaises(InitializationError, CountingQuotientFilter.frombytes, with_header(cqf_data, load=0.05))
        bad_slots = cqf_data[:runs_end] + bytes([cqf_data[runs_end] ^ 0xFF]) + cqf_data[runs_end + 1 :]
        self.assertRaises(InitializationError, CountingQuotientFilter.frombytes, bad_slots)
        for cls in (QuotientFilter, CountingQuotientFilter):
            self.assertRaises(InitializationError, lambda cls=cls: cls(filepath="./definitely/not/here.qf"))
            with NamedTemporaryFile(dir=os.getcwd(), suffix=".qf") as fobj:
                self.assertRaises(InitializationError, lambda cls=cls, path=fobj.name: cls(filepath=path))  # empty


class TestNoWrapAround(unittest.TestCase):
    """The runs continue past the last quotient instead of wrapping around"""

    def test_runs_reach_past_the_end(self):
        """crowding the last quotient fills the extra slots after it, then raises instead of wrapping"""
        qf = QuotientFilter(quotient=10, auto_expand=False)
        last = qf.size - 1
        added = []
        with self.assertRaises(QuotientFilterError):
            for i in range(qf.size):
                qf.add_alt((last << qf.remainder) | i)
                added.append(i)
        self.assertGreater(len(added), 200)  # the extra slots after the last quotient held these
        self.assertEqual(qf.elements_added, len(added))
        self.assertTrue(all(qf.check_alt((last << qf.remainder) | i) for i in added))
        self.assertTrue(qf.validate_metadata())

    def test_counting_runs_reach_past_the_end(self):
        """the counting filter raises the same way, and keeps its counts"""
        cqf = CountingQuotientFilter(quotient=10, auto_expand=False)
        last = cqf.size - 1
        added = []
        with self.assertRaises(QuotientFilterError):
            for i in range(cqf.size):
                cqf.add_alt((last << cqf.remainder) | i, 2)
                added.append(i)
        self.assertGreater(len(added), 100)
        self.assertEqual((cqf.unique_elements, cqf.elements_added), (len(added), 2 * len(added)))
        self.assertTrue(all(cqf.check_alt((last << cqf.remainder) | i) == 2 for i in added))
        self.assertTrue(cqf.validate_metadata())

    def test_shrinking_past_the_end(self):
        """a resize whose runs would not fit raises and leaves the filter unchanged"""
        qf = QuotientFilter(quotient=11, auto_expand=False)
        for i in range(500):  # all in the last quotient; the smaller filter has fewer slots from there
            qf.add_alt(0xFFFFFFFF - i)
        before = bytes(qf)
        self.assertRaises(QuotientFilterError, lambda: qf.resize(10))
        self.assertEqual(bytes(qf), before)


class TestRemainderSpans(unittest.TestCase):
    """Reading and writing consecutive remainders at once matches doing it one slot at a time"""

    def test_spans_match_single_slots(self):
        rng = random.Random(3)
        for quotient in range(3, 32):  # every remainder width: packed, and whole bytes (8 and 16 bits)
            with self.subTest(quotient=quotient):
                slots = Slots(min(quotient, 12), 32 - quotient)  # a small filter with this remainder width
                r, n = slots.remainder, slots.nslots
                expected = [rng.getrandbits(r) for _ in range(n)]
                for i, value in enumerate(expected):
                    slots._set(i, value)
                for _ in range(40):
                    start = rng.randrange(n)
                    stop = rng.randrange(start, min(n, start + 70) + 1)  # sometimes empty
                    self.assertEqual(slots._get_span(start, stop), expected[start:stop])
                    values = [rng.getrandbits(r) for _ in range(stop - start)]
                    slots._set_span(start, values)
                    expected[start:stop] = values
                self.assertEqual([slots._get(i) for i in range(n)], expected)


class TestLongClusters(unittest.TestCase):
    """A block offset is 16 bits: a change that needs a larger one raises and changes nothing"""

    def test_offset_limit(self):
        slots = Slots(17, 15)
        slots.replace(0, list(range(1 << 15)))  # a run holds at most 2**15 remainders
        slots.replace(1, list(range(1 << 15)))
        before = slots.tobytes()
        # block 1 starts at slot 64; runs of quotients below 64 would fill it to slot 65,599: an offset of 65,536
        self.assertRaises(QuotientFilterError, lambda: slots.replace(2, list(range(64))))
        self.assertEqual(slots.tobytes(), before)

        slots.replace(2, list(range(63)))  # an offset of 65,535, the largest
        self.assertTrue(slots.check())
        before = slots.tobytes()
        self.assertRaises(QuotientFilterError, lambda: slots.insert(2, 100))
        self.assertRaises(QuotientFilterError, lambda: slots.insert(5, 0))
        self.assertEqual(slots.tobytes(), before)
        slots.insert(1100, 0)  # past the cluster
        self.assertTrue(slots.check())


class TestRandomOperations(unittest.TestCase):
    """Random adds, removes, and resizes agree with a set (or a Counter)"""

    def test_quotient_filter_matches_a_set(self):
        rng = random.Random(7)
        qf = QuotientFilter(quotient=6)
        expected: set[int] = set()
        for step in range(3000):
            h = rng.getrandbits(32)
            if rng.random() < 0.3 and expected:
                h = rng.choice(sorted(expected))
                qf.remove_alt(h)
                expected.discard(h)
            else:
                qf.add_alt(h)
                expected.add(h)
            if step % 500 == 0:
                qf.resize(qf.quotient + 1) if qf.quotient < 12 else None
        self.assertEqual(qf.get_hashes(), sorted(expected))
        self.assertEqual(qf.elements_added, len(expected))
        self.assertTrue(qf.validate_metadata())

    def test_counting_quotient_filter_matches_a_counter(self):
        rng = random.Random(11)
        cqf = CountingQuotientFilter(quotient=6)
        expected: Counter = Counter()
        pool = [rng.getrandbits(32) for _ in range(150)]
        for _ in range(3000):
            h = rng.choice(pool)
            n = rng.choice((1, 1, 2, 7, 300))
            if rng.random() < 0.35:
                cqf.remove_alt(h, n)
                expected[h] = max(expected[h] - n, 0)
            else:
                cqf.add_alt(h, n)
                expected[h] += n
        expected += Counter()  # drop the zero counts
        self.assertEqual(cqf.get_hashes(), sorted(expected.items()))
        self.assertEqual(cqf.elements_added, sum(expected.values()))
        self.assertTrue(cqf.validate_metadata())


class TestOnDisk(unittest.TestCase):
    """The on-disk quotient filters"""

    PAIRS = ((QuotientFilterOnDisk, QuotientFilter), (CountingQuotientFilterOnDisk, CountingQuotientFilter))

    def test_create_close_reopen(self):
        """a new file holds the filter in the export format; reopening it, with either class, loads it"""
        for ondisk_cls, memory_cls in self.PAIRS:
            with self.subTest(cls=ondisk_cls.__name__), NamedTemporaryFile(dir=os.getcwd(), suffix=".qf") as fobj:
                with ondisk_cls(fobj.name, 8) as flt:
                    for i in range(150):
                        flt.add(str(i))
                    self.assertEqual(flt.filepath, Path(fobj.name).resolve())
                expected = build(memory_cls, n=150, quotient=8) if memory_cls is QuotientFilter else None
                if expected is None:
                    expected = memory_cls(8)
                    for i in range(150):
                        expected.add(str(i))
                self.assertEqual(Path(fobj.name).read_bytes(), bytes(expected))
                with ondisk_cls(fobj.name, 20) as again:  # the quotient of an existing file is not changed
                    same(self, expected, again)
                same(self, expected, memory_cls(filepath=fobj.name))

    def test_changes_are_written_through(self):
        """adds, removes, and clear change the file in place"""
        for ondisk_cls, memory_cls in self.PAIRS:
            with self.subTest(cls=ondisk_cls.__name__), NamedTemporaryFile(dir=os.getcwd(), suffix=".qf") as fobj:
                with ondisk_cls(fobj.name, 8) as flt:
                    for i in range(40):
                        flt.add(str(i))
                    flt.remove("3")
                    flt.export(fobj.name)  # its own file: nothing to write
                self.assertFalse(memory_cls(filepath=fobj.name).check("3"))
                self.assertTrue(memory_cls(filepath=fobj.name).check("4"))
                with ondisk_cls(fobj.name) as flt:
                    flt.clear()
                self.assertEqual(memory_cls(filepath=fobj.name).elements_added, 0)

    def test_expanding_rewrites_the_file(self):
        """expanding makes the file bigger; it reloads with the new quotient"""
        for ondisk_cls, memory_cls in self.PAIRS:
            with self.subTest(cls=ondisk_cls.__name__), NamedTemporaryFile(dir=os.getcwd(), suffix=".qf") as fobj:
                with ondisk_cls(fobj.name, 4) as flt:
                    for i in range(100):
                        flt.add(str(i))
                    quotient = flt.quotient
                self.assertGreater(quotient, 4)
                self.assertEqual(os.path.getsize(fobj.name), HEADER.size + layout(quotient, 32 - quotient)[1])
                loaded = memory_cls(filepath=fobj.name)
                self.assertEqual(loaded.quotient, quotient)
                self.assertTrue(all(loaded.check(str(i)) for i in range(100)))

    def test_export_and_close(self):
        """export writes another file or a stream; a closed filter cannot be used"""
        for ondisk_cls, memory_cls in self.PAIRS:
            with (
                self.subTest(cls=ondisk_cls.__name__),
                NamedTemporaryFile(dir=os.getcwd(), suffix=".qf") as fobj,
                NamedTemporaryFile(dir=os.getcwd(), suffix=".qf") as other,
            ):
                flt = ondisk_cls(fobj.name, 8)
                flt.add("a")
                flt.export(other.name)
                with BytesIO() as stream:
                    flt.export(stream)
                    self.assertEqual(stream.getvalue(), Path(other.name).read_bytes())
                flt.close()
                flt.close()  # closing twice is fine
                saved = Path(fobj.name).read_bytes()
                for use in (
                    lambda f=flt: f.check("a"),
                    lambda f=flt: f.add("b"),
                    lambda f=flt: f.remove("a"),
                    lambda f=flt: f.get_hashes(),
                    lambda f=flt: bytes(f),
                    lambda f=flt, path=fobj.name: f.export(path),
                    lambda f=flt, path=other.name: f.export(path),
                ):
                    self.assertRaises(ValueError, use)
                self.assertEqual(Path(fobj.name).read_bytes(), saved)
                self.assertTrue(memory_cls(filepath=fobj.name).check("a"))
                self.assertTrue(memory_cls(filepath=other.name).check("a"))
                self.assertRaises(NotSupportedError, lambda cls=ondisk_cls: cls.frombytes(b""))

    def test_invalid_file(self):
        """an existing file that is not a valid export raises InitializationError"""
        for ondisk_cls, _ in self.PAIRS:
            with self.subTest(cls=ondisk_cls.__name__), NamedTemporaryFile(dir=os.getcwd(), suffix=".qf") as fobj:
                Path(fobj.name).write_bytes(b"not a quotient filter")
                self.assertRaises(InitializationError, lambda cls=ondisk_cls, path=fobj.name: cls(path))
