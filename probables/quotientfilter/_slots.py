"""Storage and core algorithms of the rank-and-select quotient filters

Based on the rank-and-select quotient filter (RSQF) of Pandey, Bender, Johnson, and Patro, "A General-Purpose
Counting Filter: Making Every Bit Count" (SIGMOD 2017, section 3), and its reference implementation,
https://github.com/saltsystemslab/cqf

Each hash is split into a quotient (its top `q` bits) and a remainder (the other `r` bits). There is one slot per
quotient; a remainder is stored in its home slot (its quotient) or, when that is taken, in the next slots after it:

* the remainders with the same quotient form a run, in consecutive slots; runs are in quotient order, and a run
  never starts before its home slot
* `occupieds` has one bit per quotient: set when the quotient has a run
* `runends` has one bit per slot: set on the last slot of each run

The k-th set bit of `occupieds` and the k-th set bit of `runends` belong to the same run, so the run of quotient
`b` ends at ``SELECT(runends, RANK(occupieds, b))``. To keep rank and select to a word or two, the slots are grouped
in blocks of 64, and each block stores an offset: the number of slots at the start of the block that hold runs of
quotients before the block (the reference implementation's definition; the paper's O_i also counts slot i's run).

How this differs from the paper:

* each field is stored in its own region (the paper interleaves them per block): in Python, typed arrays are
  faster to read than fields packed into block records, and the metadata is small (18 bytes per 64 slots)
* offsets are 16 bits (8 in the paper, which handles overflow by scanning); a change that would need a larger one
  (a cluster of more than 65,535 slots, which random hashes do not make) raises instead
* there is no wrap-around: as in the reference implementation, about 10 * sqrt(2^q) extra slots after the last
  quotient hold the runs that reach past it
* runs are kept sorted, so a lookup stops early and the same elements always give the same bytes
* adding or removing one remainder moves the slots after it up or down one, as in the paper and the reference
  implementation; any other change to a run (a new count) lays out that run and the runs after it again, up to the
  first one that does not move
"""

import math
import sys
from array import array

from probables.exceptions import QuotientFilterError

_M64 = (1 << 64) - 1
_MAX_OFFSET = 0xFFFF
_SPAN_MIN = 4  # moving more slots than this reads and writes them at once
_LITTLE_ENDIAN = sys.byteorder == "little"


def _select(word: int, rank: int) -> int:
    """The position of the rank-th (0-based) set bit of the 64-bit word, or 64 if there are not that many"""
    for _ in range(rank):
        word &= word - 1
    return (word & -word).bit_length() - 1 if word else 64


def _low_bits(n: int) -> int:
    """A mask of the n lowest bits of a word"""
    return _M64 if n >= 64 else (1 << n) - 1


def layout(quotient: int, remainder: int) -> tuple[int, int]:
    """The number of blocks, and of bytes, of the slots for a quotient and remainder size"""
    size = 1 << quotient
    nblocks = (size + 10 * math.isqrt(size) + 63) // 64 + 1
    return nblocks, nblocks * 18 + (nblocks * 64 * remainder + 7) // 8


class Slots:
    """The slots, runs, and metadata of a rank-and-select quotient filter

    The bytes are, in order: `occupieds` and `runends` (one 64-bit little-endian word per block), the offsets (a
    16-bit word per block), and the remainders, `r` bits each, slot 0 in the lowest bits. They live in a
    `bytearray`, or in a memory-mapped file for the on-disk filters.

    Args:
        quotient (int): The number of quotient bits; there are 2^quotient home slots
        remainder (int): The number of remainder bits
        buffer: The bytes to use (a `bytearray`, or a writable `mmap`); a new, empty `bytearray` if None"""

    __slots__ = (
        "quotient",
        "remainder",
        "nblocks",
        "nslots",
        "nbytes",
        "buffer",
        "_occ",
        "_run",
        "_off",
        "_get",
        "_set",
        "_get_span",
        "_set_span",
    )

    def __init__(self, quotient: int, remainder: int, buffer=None):
        self.quotient, self.remainder = quotient, remainder
        self.nblocks, self.nbytes = layout(quotient, remainder)
        self.nslots = self.nblocks * 64
        self.buffer = bytearray(self.nbytes) if buffer is None else buffer
        view = memoryview(self.buffer)
        words = 8 * self.nblocks
        self._occ = view[:words].cast("Q")
        self._run = view[words : 2 * words].cast("Q")
        self._off = view[2 * words : 2 * words + 2 * self.nblocks].cast("H")
        self._get, self._set, self._get_span, self._set_span = self._remainder_access(
            view[2 * words + 2 * self.nblocks :]
        )

    def _remainder_access(self, view: memoryview):
        """Functions to get and set the remainder of a slot, and of consecutive slots (`get_span(start, stop)` and
        `set_span(start, values)`)"""
        r = self.remainder
        if r in (8, 16) and _LITTLE_ENDIAN:  # whole bytes: a typed view
            fmt = "B" if r == 8 else "H"
            typed = view.cast(fmt)

            def get_span_typed(start: int, stop: int) -> list[int]:
                return typed[start:stop].tolist()

            def set_span_typed(start: int, values: list[int]) -> None:
                typed[start : start + len(values)] = array(fmt, values)

            return typed.__getitem__, typed.__setitem__, get_span_typed, set_span_typed
        mask = (1 << r) - 1
        shifts = [k * r for k in range(8)]  # eight remainders fill exactly r bytes

        def get_span(start: int, stop: int) -> list[int]:
            if stop <= start:
                return []
            n = stop - start
            bit = start * r
            value = int.from_bytes(view[bit >> 3 : (stop * r + 7) >> 3], "little") >> (bit & 7)
            data = (value & ((1 << (n * r)) - 1)).to_bytes((n + 7) // 8 * r, "little")  # whole groups of eight
            out = []
            for i in range(0, len(data), r):
                group = int.from_bytes(data[i : i + r], "little")
                out.extend((group >> s) & mask for s in shifts)
            del out[n:]
            return out

        def set_span(start: int, values: list[int]) -> None:
            n = len(values)
            if not n:
                return
            padded = values + [0] * (-n % 8)
            data = b"".join(
                sum(v << s for v, s in zip(padded[i : i + 8], shifts, strict=True)).to_bytes(r, "little")
                for i in range(0, len(padded), 8)
            )
            bit = start * r
            first, shift = bit >> 3, bit & 7
            last = (bit + n * r + 7) >> 3
            old = int.from_bytes(view[first:last], "little") & ~(((1 << (n * r)) - 1) << shift)
            view[first:last] = (old | (int.from_bytes(data, "little") << shift)).to_bytes(last - first, "little")

        def get(i: int) -> int:
            bit = i * r
            start = bit >> 3
            return (int.from_bytes(view[start : start + (((bit & 7) + r + 7) >> 3)], "little") >> (bit & 7)) & mask

        def set_(i: int, value: int) -> None:
            bit = i * r
            start = bit >> 3
            shift = bit & 7
            end = start + ((shift + r + 7) >> 3)
            word = int.from_bytes(view[start:end], "little") & ~(mask << shift)
            view[start:end] = (word | (value << shift)).to_bytes(end - start, "little")

        return get, set_, get_span, set_span

    # --- rank and select over the metadata ---

    def occupied(self, quot: int) -> bool:
        """Whether the quotient has a run"""
        return bool((self._occ[quot >> 6] >> (quot & 63)) & 1)

    def run_end(self, slot: int) -> int:
        """The last slot of the run of the last occupied quotient up to `slot`, or `slot` if that run ends before it"""
        block, pos = slot >> 6, slot & 63
        offset = self._off[block]
        rank = (self._occ[block] & _low_bits(pos + 1)).bit_count()
        if rank == 0:  # no run starts in this block up to slot: only runs from earlier blocks can reach it
            return slot if offset <= pos else 64 * block + offset - 1
        # skip the runs of earlier quotients (the offset), then select the rank-th run end
        block += offset >> 6
        words = self._run[block] & ~_low_bits(offset & 63)
        rank -= 1
        end = _select(words, rank)
        while end == 64:
            rank -= words.bit_count()
            block += 1
            words = self._run[block]
            end = _select(words, rank)
        return max(slot, 64 * block + end)

    def run_start(self, quot: int) -> int:
        """Where the run of the quotient starts, or would start if it had none"""
        return 0 if quot == 0 else max(quot, self.run_end(quot - 1) + 1)

    def _unused_after(self, slot: int) -> int:
        """How many slots from `slot` are certainly in use; 0 if `slot` is unused"""
        block, pos = slot >> 6, slot & 63
        offset = self._off[block]
        occupieds = (self._occ[block] & _low_bits(pos + 1)).bit_count()
        if offset <= pos:
            return occupieds - ((self._run[block] & _low_bits(pos)) >> offset).bit_count()
        return offset - pos + occupieds

    def first_unused(self, slot: int) -> int:
        """The first unused slot at or after `slot`; the number of slots if every one after it is in use"""
        while True:
            if slot >= self.nslots:
                return self.nslots
            used = self._unused_after(slot)
            if used == 0:
                return slot
            slot += used

    def _next_set(self, words: memoryview, bit: int, stop: int = -1) -> int:
        """The first set bit at or after `bit` in the bit vector, or -1; with `stop`, only the words before the one
        holding bit `stop` are certainly searched (the caller ignores bits from `stop` on)"""
        block = bit >> 6
        last = self.nblocks if stop < 0 else min(self.nblocks, (stop >> 6) + 1)
        if block >= last:
            return -1
        word = words[block] & ~_low_bits(bit & 63)
        while not word:
            block += 1
            if block >= last:
                return -1
            word = words[block]
        return 64 * block + (word & -word).bit_length() - 1

    # --- runs ---

    def read(self, start: int, end: int) -> list[int]:
        """The remainders in the slots from `start` to `end`, inclusive"""
        if end - start >= _SPAN_MIN:
            return self._get_span(start, end + 1)
        get = self._get
        return [get(i) for i in range(start, end + 1)]

    def run(self, quot: int) -> list[int]:
        """The remainders in the run of the quotient ([] if it has none)"""
        if not self.occupied(quot):
            return []
        return self.read(self.run_start(quot), self.run_end(quot))

    def contains(self, quot: int, rem: int) -> bool:
        """Whether the run of the quotient holds the remainder; the run must be sorted"""
        if not self.occupied(quot):
            return False
        get = self._get
        for i in range(self.run_start(quot), self.run_end(quot) + 1):
            value = get(i)
            if value >= rem:
                return value == rem
        return False

    def runs(self, start: int = 0, stop: int = -1):
        """Yield the (quotient, first slot, last slot) of each run, in order; from the run of the first occupied
        quotient at or after `start`, up to (not including) the first run that starts at or after `stop`"""
        pos = 0
        quot = self._next_set(self._occ, start, stop)
        if quot > 0:
            pos = self.run_start(quot)
        while quot != -1:
            first = max(pos, quot)
            if 0 <= stop <= first:
                return
            last = self._next_set(self._run, first)
            yield quot, first, last
            pos = last + 1
            quot = self._next_set(self._occ, quot + 1, stop)

    def _collect(self, first: int, quot: int, runs: list[list]) -> int:
        """Append [quotient, remainders] for the runs in the slots from `first` to the next unused slot (a
        cluster, or the rest of one), starting with the first occupied quotient at or after `quot`

        Returns:
            int: The unused slot that ends them"""
        unused = self.first_unused(first)
        for q, start, end in self.runs(quot, unused):
            runs.append([q, self.read(start, end)])
        return unused

    def replace(self, quot: int, values: list[int]) -> None:
        """Make `values` the run of the quotient (no run if empty), moving the runs after it as needed

        Raises:
            QuotientFilterError: When the runs would reach past the last slot"""
        if values and self.occupied(quot):  # the same length: change it in place
            first, last = self.run_start(quot), self.run_end(quot)
            if last - first + 1 == len(values):
                set_ = self._set
                for i, value in enumerate(values, first):
                    set_(i, value)
                return
        prev_end = self.run_end(quot - 1) if quot else -1  # the end of the runs before it, if they reach that far
        start = max(quot, prev_end + 1)
        runs: list[list] = []
        old_end = self._collect(start, quot, runs)
        if runs and runs[0][0] == quot:
            if values:
                runs[0][1] = values
            else:
                del runs[0]
        elif values:
            runs.insert(0, [quot, values])
        old_quotients = [q for q, _ in runs if q != quot]
        if self.occupied(quot):
            old_quotients.append(quot)

        end, old_end = self._lay_out(start, old_end, runs)
        self._write(quot, prev_end, start, max(old_end, end), old_quotients=old_quotients, runs=runs)

    def _lay_out(self, start: int, old_end: int, runs: list[list]) -> tuple[int, int]:
        """Where the runs end when laid out from `start`; a run that grows can reach the next cluster, whose runs are
        then added to `runs` and move too

        Returns:
            tuple: The end of the new runs, and of the old slots they replace
        Raises:
            QuotientFilterError: When the runs would reach past the last slot"""
        while True:
            end = start
            for q, vals in runs:
                end = max(end, q) + len(vals)
            if end > self.nslots:
                raise QuotientFilterError("Unable to insert the element; the runs reach past the last slot")
            nxt = old_end
            while nxt < end and self._unused_after(nxt) == 0:
                nxt += 1
            if nxt >= end:
                return end, old_end
            old_end = self._collect(nxt, runs[-1][0] + 1, runs)

    def insert(self, quot: int, value: int) -> bool:
        """Add `value` to the run of the quotient, in order, unless it is there already. As in the reference
        implementation, the slots from where it goes up to the next unused slot move up one with their run ends,
        and each block whose start they cross has one more slot taken by earlier runs; `replace` handles any change

        Returns:
            bool: Whether it was added (False if it was there already)
        Raises:
            QuotientFilterError: When the runs would reach past the last slot, or an offset past 16 bits"""
        get, run = self._get, self._run
        pos = self.run_start(quot)
        new_run = not self.occupied(quot)
        end = -1
        if not new_run:
            end = self.run_end(quot)
            while pos <= end and get(pos) < value:
                pos += 1
            if pos <= end and get(pos) == value:
                return False
        unused = self.first_unused(pos)
        if unused >= self.nslots:
            raise QuotientFilterError("Unable to insert the element; the runs reach past the last slot")
        off, moved_blocks = self._off, range((quot >> 6) + 1, (unused >> 6) + 1)
        if any(off[block] == _MAX_OFFSET for block in moved_blocks):
            raise QuotientFilterError("Unable to insert the element; a cluster would be too long")
        self._shift_up(pos, unused, value)
        self._run_ends_up(pos, unused)
        if new_run or pos > end:  # pos ends the run: a new run of one slot, or a new last slot
            run[pos >> 6] |= 1 << (pos & 63)
            if not new_run:
                run[end >> 6] &= ~(1 << (end & 63)) & _M64
        else:  # inside the run, whose end moved up with the shift
            run[pos >> 6] &= ~(1 << (pos & 63)) & _M64
        self._occ[quot >> 6] |= 1 << (quot & 63)
        for block in moved_blocks:
            off[block] += 1
        return True

    def delete(self, quot: int, value: int) -> None:
        """Remove `value` from the run of the quotient; it must be there. As in the reference implementation, the
        slots after it move down one with their run ends, up to the next unused slot or the next run in its home slot
        (a run never moves below its quotient); each block whose earlier runs end in the moved slots has one fewer
        slot taken by them"""
        get = self._get
        first, end = self.run_start(quot), self.run_end(quot)
        pos = first
        while get(pos) != value:
            pos += 1
        stop = self.first_unused(end + 1)
        for q, start, _ in self.runs(quot + 1, stop):
            if q == start:  # in its home slot: it and the runs after it stay
                stop = start
                break
        self._shift_down(pos, stop)
        self._run_ends_down(pos, stop)
        if first == end:  # the run is gone
            self._occ[quot >> 6] &= ~(1 << (quot & 63)) & _M64
        elif pos == end:  # its last slot is gone: the one before it ends the run
            self._run[(pos - 1) >> 6] |= 1 << ((pos - 1) & 63)
        off = self._off
        for block in range((quot >> 6) + 1, ((stop - 1) >> 6) + 1):
            offset = off[block]
            if offset and 64 * block + offset - 1 >= pos:
                off[block] = offset - 1

    def _put(self, start: int, values: list[int]) -> None:
        """Write the remainders of the slots from `start`; a few one at a time, more at once"""
        if len(values) > _SPAN_MIN:
            self._set_span(start, values)
        else:
            set_ = self._set
            for i, value in enumerate(values, start):
                set_(i, value)

    def _shift_up(self, pos: int, unused: int, value: int) -> None:
        """Move the remainders from `pos` to `unused - 1` up one slot and put `value` at `pos`"""
        if unused - pos > _SPAN_MIN:
            self._set_span(pos, [value, *self._get_span(pos, unused)])
            return
        get, set_ = self._get, self._set
        for i in range(unused, pos, -1):
            set_(i, get(i - 1))
        set_(pos, value)

    def _shift_down(self, pos: int, stop: int) -> None:
        """Move the remainders from `pos + 1` to `stop - 1` down one slot, clearing the slot at `stop - 1`"""
        if stop - pos > _SPAN_MIN:
            self._set_span(pos, [*self._get_span(pos + 1, stop), 0])
            return
        get, set_ = self._get, self._set
        for i in range(pos, stop - 1):
            set_(i, get(i + 1))
        set_(stop - 1, 0)

    def _run_ends_up(self, pos: int, unused: int) -> None:
        """Move the run end bits from `pos` to `unused - 1` up one (the bit at `unused` is clear)"""
        run = self._run
        bottom, top = pos >> 6, unused >> 6
        for block in range(top, bottom - 1, -1):
            lo = pos - 64 * block if block == bottom else 0
            hi = unused - 64 * block if block == top else 64
            word = run[block]
            moved = (word & _low_bits(hi) & ~_low_bits(lo)) << 1
            kept = word & ~(_low_bits(hi + 1) & ~_low_bits(lo))
            carry = run[block - 1] >> 63 if block > bottom else 0  # the last bit of the block below, not yet moved
            run[block] = (kept | moved | carry) & _M64

    def _run_ends_down(self, pos: int, stop: int) -> None:
        """Move the run end bits from `pos + 1` to `stop - 1` down one, clearing the bit at `stop - 1`"""
        run = self._run
        bottom, top = pos >> 6, (stop - 1) >> 6
        for block in range(bottom, top + 1):
            lo = pos - 64 * block if block == bottom else 0
            hi = stop - 64 * block if block == top else 64
            word = run[block]
            region = _low_bits(hi) & ~_low_bits(lo)
            moved = (word >> 1) & _low_bits(hi - 1) & ~_low_bits(lo)
            carry = (run[block + 1] & 1) << 63 if block < top else 0  # the first bit of the block above, not yet moved
            run[block] = (word & ~region) | moved | carry

    def fill(self, runs: list[list]) -> None:
        """Lay out the runs, [quotient, remainders] in increasing quotient order, in empty slots; one pass, where
        `replace` for each run would scan the rest of the slots each time

        Raises:
            QuotientFilterError: When the runs would reach past the last slot"""
        end = 0
        for q, vals in runs:
            end = max(end, q) + len(vals)
        if end > self.nslots:
            raise QuotientFilterError("Unable to insert the elements; the runs reach past the last slot")
        if runs:
            self._write(0, -1, 0, end, old_quotients=[], runs=runs)

    def _write(
        self, quot: int, prev_end: int, start: int, stop: int, *, old_quotients: list[int], runs: list[list]
    ) -> None:
        """Clear the slots from `start` to `stop` and the old quotients' bits, write the runs from `start`, and
        update the offsets of the blocks after the block of `quot` (its first changed run) up to `stop`

        Raises:
            QuotientFilterError: When an offset would not fit in 16 bits; nothing is changed"""
        offsets = self._new_offsets(quot, prev_end, start, stop, runs)
        occ, run = self._occ, self._run
        for q in old_quotients:
            occ[q >> 6] &= ~(1 << (q & 63)) & _M64
        self._clear_run_ends(start, stop)
        span = [0] * (stop - start)  # the new remainders of the slots from start to stop
        pos = start
        for q, vals in runs:
            pos = max(pos, q)
            span[pos - start : pos - start + len(vals)] = vals
            pos += len(vals)
            occ[q >> 6] |= 1 << (q & 63)
            run[(pos - 1) >> 6] |= 1 << ((pos - 1) & 63)
        self._put(start, span)
        self._off[(quot >> 6) + 1 : (quot >> 6) + 1 + len(offsets)] = array("H", offsets)

    def _clear_run_ends(self, start: int, stop: int) -> None:
        """Clear the run end bits from `start` to `stop - 1`"""
        run = self._run
        for block in range(start >> 6, ((stop - 1) >> 6) + 1):
            lo = max(start - 64 * block, 0)
            hi = min(stop - 64 * block, 64)
            run[block] &= ~(_low_bits(hi) & ~_low_bits(lo)) & _M64

    @staticmethod
    def _new_offsets(quot: int, prev_end: int, start: int, stop: int, runs: list[list]) -> list[int]:
        """The offsets of the blocks after the block of `quot` up to `stop` once the runs are laid out from `start`.
        The offset of a block is the slots at its start taken by runs of quotients before it; for these blocks, the
        last earlier run is one of the new runs or the one ending at `prev_end`

        Raises:
            QuotientFilterError: When an offset would not fit in 16 bits"""
        pos = start
        ends: list[tuple[int, int]] = []  # (quotient, last slot) of each run, in order
        for q, vals in runs:
            pos = max(pos, q) + len(vals)
            ends.append((q, pos - 1))
        offsets = []
        idx = 0
        last_end = prev_end
        for block in range((quot >> 6) + 1, ((stop - 1) >> 6) + 1):
            first_slot = 64 * block
            while idx < len(ends) and ends[idx][0] < first_slot:
                last_end = ends[idx][1]
                idx += 1
            offsets.append(max(last_end - first_slot + 1, 0))
        if offsets and max(offsets) > _MAX_OFFSET:
            raise QuotientFilterError("Unable to change the run; a cluster would be too long")
        return offsets

    def clear(self) -> None:
        """Remove every run"""
        self.buffer[: self.nbytes] = bytes(self.nbytes)

    def check(self) -> bool:
        """Check the metadata: the runs are in order and start at or after their home slots, every run end has a
        run, the offsets match the runs, and the unused slots hold 0

        Returns:
            bool: True if all of that holds"""
        occ_bits = sum(w.bit_count() for w in self._occ)
        size = 1 << self.quotient
        beyond = self._occ[size >> 6] if size & 63 else 0  # quotients past the last one, in a partial block
        if occ_bits != sum(w.bit_count() for w in self._run) or beyond >> (size & 63):
            return False
        if any(self._occ[b] for b in range(self._home_blocks(), self.nblocks)):
            return False
        used = bytearray(self.nslots)
        ends: list[tuple[int, int]] = []
        for quot, first, last in self.runs():
            if last == -1 or first < quot:
                return False
            used[first : last + 1] = b"\x01" * (last - first + 1)
            ends.append((quot, last))
        if len(ends) != occ_bits or any(not used[i] and self._get(i) for i in range(self.nslots)):
            return False
        idx, last_end = 0, -1
        for block in range(self.nblocks):
            while idx < len(ends) and ends[idx][0] < 64 * block:
                last_end = ends[idx][1]
                idx += 1
            if self._off[block] != max(last_end - 64 * block + 1, 0):
                return False
        return True

    def _home_blocks(self) -> int:
        """The number of blocks that hold home slots (quotients)"""
        return ((1 << self.quotient) + 63) >> 6

    def tobytes(self) -> bytes:
        """The slots, little-endian"""
        data = bytes(self.buffer[: self.nbytes])
        return data if _LITTLE_ENDIAN else _swap_words(data, self.nblocks)

    @classmethod
    def frombytes(cls, quotient: int, remainder: int, data) -> "Slots":
        """Slots from the little-endian bytes of `tobytes()`"""
        buffer = bytearray(data)
        if not _LITTLE_ENDIAN:
            buffer = bytearray(_swap_words(bytes(buffer), layout(quotient, remainder)[0]))
        return cls(quotient, remainder, buffer)


def _swap_words(data: bytes, nblocks: int) -> bytes:  # pragma: no cover - big-endian machines
    """Swap the byte order of the metadata words between little-endian and native (the remainders are always
    packed little-endian on big-endian machines)"""
    words = array("Q", data[: 16 * nblocks])
    words.byteswap()
    offsets = array("H", data[16 * nblocks : 18 * nblocks])
    offsets.byteswap()
    return words.tobytes() + offsets.tobytes() + data[18 * nblocks :]
