# PyProbables Changelog

### Version 0.8.0 (unreleased)

***Breaking Changes***
* The pre-hashed argument of the `*_alt` methods of `HyperLogLog`, `HyperLogLogPlusPlus`, `QuotientFilter` and `CountingQuotientFilter` is named `hash_value` (it was `_hash`, or `value` in `HyperLogLogPlusPlus`); only calls that pass it by keyword change
* `CuckooFilter.load_factor` is a property, as on the quotient filters; write `cko.load_factor` instead of `cko.load_factor()`
* `CuckooFilter` and `CountingCuckooFilter` support `len()` (the number of elements added, with repeats for the counting filter), so an empty filter is falsy, like the quotient filters and HyperLogLog
* `CountingCuckooFilter.remove()` returns the count after removing (0 if absent) instead of `True`/`False`, and `add()` returns the new count, like `CountingBloomFilter` and `CountingQuotientFilter`; `if ccf.remove(key):` is now false when the last copy is removed
* Negative `num_els`: `HeavyHitters.add` raises `NotSupportedError` (lowering a count is a removal, which it does not support) and `CountingBloomFilter.add`/`remove` raise `ValueError` (add acted as a remove, and remove as an add). A plain Count-Min Sketch still accepts negative counts, and `StreamThreshold` now stops tracking a key that a negative count drops below the threshold
* Count-Min Sketch `query_type` accepts only `'min'` (or `None`), `'mean'` and `'mean-min'`, and raises `ValueError` for anything else; other values silently became `'min'`, hiding typos. `HeavyHitters` and `StreamThreshold` raise `NotSupportedError` when it is changed, since their tracked counts were computed with the old query
* `estimate_elements()` returns `UINT64_T_MAX` instead of -1 when every bit is set, as the C library does; the -1 also went into `elements_added` of a union or intersection, which then failed to export
* Only the sizing arguments are positional; every other constructor and `frombytes` argument must be passed by name (e.g. `BloomFilter(est_elements, false_positive_rate, *, filepath=..., hash_function=...)`, `CountMinSketch(width, depth, *, ...)`, `QuotientFilter(quotient, *, ...)`). Arguments in the wrong position were silently bound to the wrong parameter, e.g. `RotatingBloomFilter(10, 0.1, "/path")` set `max_queue_size`. `RotatingBloomFilter.frombytes` gets a `max_queue_size` default of 10, and `BloomFilterOnDisk` loses its `hex_string` parameter, which only raised `NotSupportedError`
* Bloom filter `est_elements` must be an integer (NumPy integers work; floats and `bool` raise `InitializationError`); a float built a filter whose export then failed. `ExpandingBloomFilter` and `RotatingBloomFilter` require both `est_elements` and `false_positive_rate` unless loading a file (`est_elements` defaulted to 100)
* `BloomFilterOnDisk` loads a non-empty file at `filepath` instead of overwriting it with a new filter when `est_elements` and `false_positive_rate` are given, so reopening a filter the same way it was created keeps its data
* A `filepath` that does not exist raises `InitializationError` in `BloomFilter`, `CountingBloomFilter`, `ExpandingBloomFilter`, `RotatingBloomFilter` and the Count-Min Sketch classes, as it already did for the cuckoo filters and HyperLogLog; they silently built an empty object, even when `filepath` was mistyped. To load a file only if it exists, check first, e.g. `BloomFilter(filepath=p) if p.exists() else BloomFilter(n, fpr)`
* `QuotientFilter` and `CountingQuotientFilter` mix the hash before using its lower 32 bits, and default to the 64 bit `fnv_1a` (was `fnv_1a_32`). The lower bits of a 64 bit hash such as `fnv_1a` made long clusters (1,771 slots for 2,500 elements in 4,096 slots, against 56 now) and slowed every operation. `get_hashes()` values change; `*_alt` methods take the mixed value, the one `get_hashes()` returns Use the new `key_hash(key)` to get that value for a key
* The default FNV-1a hashes (`fnv_1a`, `fnv_1a_32`, `default_fnv_1a`) hash text as its UTF-8 bytes instead of its code points, so text and bytes keys agree and filters match the C libraries; ASCII keys hash as before. Filters and sketches that hold non-ASCII text keys must be rebuilt

* `QuotientFilter` and `CountingQuotientFilter`: `print()` and `bits_per_elm` are removed; `get_hashes()` returns the hashes in increasing order; runs that reach past the last slot continue into extra slots instead of wrapping around to the first, and `add()` raises `QuotientFilterError` when those run out, which only hashes crowded at the last quotients can cause

`CuckooFilter` and `CountingCuckooFilter` use a new layout and export format; filters exported by earlier versions raise an `InitializationError` on load and must be rebuilt from the original elements

* `Cuckoo Filter`; see [#154](https://github.com/barrust/pyprobables/issues/154)
  * Fix: the false positive rate was far above `error_rate` and grew with the number of elements (0.46 measured for `init_error_rate(0.001)` with 5,000 elements); both buckets were computed from the fingerprint alone, so any element whose fingerprint was stored anywhere was reported present. The first bucket now comes from a mix of the whole hash, which a 64-bit hash keeps independent of the fingerprint (partial-key cuckoo hashing, Fan et al. 2014)
  * Fix: `add()` skipped elements whose fingerprint was stored anywhere in the filter, and `remove()` could remove a different element with the same fingerprint
  * Fix: `CountingCuckooFilter.check()` could return the count of a different element with the same fingerprint
  * Fix: elements whose fingerprint was 0 were dropped on export, since 0 marks an empty slot; a fingerprint of 0 is now stored as 1
  * Fingerprints are stored in `array`s of 1, 2, or 4 bytes per slot (about 1/12 the memory, and half the export size at `error_rate=0.001`); checks are about 1.2x faster
  * Expanding adds a table with a one bit longer fingerprint instead of re-inserting fingerprints into a larger table, so `error_rate` bounds the false positive rate of the whole filter; add `layers` property
  * `init_error_rate()` uses `ceil(log2(4 * bucket_size / error_rate))` bit fingerprints and raises `InitializationError` if the error rate is not between 0 and 1 or needs more than 32 bits
  * `load_error_rate()` and `frombytes(error_rate=...)` check `error_rate` against the one stored in the export and raise `InitializationError` if they differ, instead of setting the fingerprint size from it
  * `expansion_rate` must be a whole number greater than 1 (`InitializationError` from the constructor, `ValueError` from the setter); `fingerprint_size` can only be changed on an empty filter
  * `buckets` (still not settable) returns a view that builds each bin when it is accessed; it used to return the filter's internal lists, so changing them changed the filter, and now it does not. `CountingCuckooBin.increment()` and `decrement()` are removed, since a bin is now a copy and changing it would not change the filter
  * `hash_function` must return a 64-bit hash for `error_rate` to hold, and is called as `hf(key, 0)` like the quotient filters and HyperLogLog (it was called as `hf(key)`), so one custom hash works for all of them
  * `max_swaps` must be at most 100,000, from the constructor or an export, so a crafted export cannot make one `add()` run billions of kicks
  * `bucket_size` must be at most 1,024, from the constructor or an export; each kick scans a bucket, so a crafted export with a huge bucket could make one `add()` run for minutes
  * Each filter picks a random seed, saved in the export; the fingerprint and first bucket come from a mix of the key's hash and the seed. Keys chosen to overload a few buckets forced an expansion at 2% load. Building a filter from the same keys twice gives different exports
* `QuotientFilter` and `CountingQuotientFilter`
  * Use the rank-and-select layout of the counting quotient filter paper (Pandey et al., SIGMOD 2017): each slot takes its remainder plus 2.25 bits, packed (14.4 bits per slot at a quotient of 20, against 19 before); checks are 10% to 30% faster, removes 20% to 40% faster, and resizes 20% to 60% faster; adds are up to 13% faster, except `QuotientFilter` adds at a quotient of 20, about 5% slower
  * Add `export()`, `frombytes()`, `bytes()` and the `filepath` argument; the export is a 40-byte header followed by the slots, the same bytes on every platform
  * Add `QuotientFilterOnDisk` and `CountingQuotientFilterOnDisk`, which keep the filter in an exported file, memory-mapped and changed in place; either the on-disk or the in-memory class can load the file. A closed on-disk filter raises `ValueError` when used
* `QuotientFilter.num_elements` is removed, as announced in 0.7.2; use `size` for the number of slots, or `len()` for the number of elements

### Version 0.7.4

* The Bloom filter `elements_added` setter raises `ValueError` for a value that is not an integer from 0 to `UINT64_T_MAX`; such values were accepted and broke `export()` later. Valid values can still be set, as in the C library
* `BloomFilter`, `CountingBloomFilter`, `BloomFilterOnDisk`, `ExpandingBloomFilter`, `RotatingBloomFilter` and `CountMinSketch` loaders check that the data is exactly the array its footer describes plus the footer, as the C libraries do; truncated data and other structures' exports loaded silently with wrong contents. Invalid data raises `InitializationError` instead of `struct.error`, `ZeroDivisionError`, `OverflowError` or `binascii.Error`
* Fix: `CountingBloomFilter.intersection` added the two counts; it now keeps the smaller one
* Fix: `frombytes` on a subclass of `BloomFilter`, `CountingBloomFilter`, `ExpandingBloomFilter` or `RotatingBloomFilter` returned the base class
* Fix: a `RotatingBloomFilter` loaded with a smaller `max_queue_size` kept every Bloom Filter; the oldest are dropped on load
* Fix: an invalid `hex_string` was silently ignored, building an empty filter; it now raises `InitializationError`
* Fix: changing the dict returned by `HeavyHitters.heavy_hitters` or `StreamThreshold.meets_threshold` corrupted the sketch; they now return copies
* `HyperLogLog` and `HyperLogLogPlusPlus` `merge` raise `TypeError` for a non-sketch argument and `SimilarityError` for a precision or hash function mismatch, like the other structures (was `AttributeError` or `NotSupportedError`)
* `CountMinSketchError` and `QuotientFilterError` can be imported from `probables`
* Count-Min Sketch `add_alt`, `remove_alt` and `check_alt` require one hash per row; fewer silently used only some rows, more raised `IndexError`. Both raise `CountMinSketchError`
* `StreamThreshold` rejects a `threshold` that is not an integer, and `HyperLogLog`/`HyperLogLogPlusPlus` a `precision` that is not one, with `InitializationError` (they failed later with unrelated `TypeError`s)
* `BloomFilterOnDisk.export` writes to an open file like the other filters, and `export(None)` raises `TypeError` instead of doing nothing
* Fix: a `BloomFilterOnDisk` whose construction failed reported an ignored `AttributeError` when it was garbage collected
* Fix: `CuckooFilter` and `CountingCuckooFilter` reported the wrong `error_rate` after `frombytes()` of a filter with a non-default `bucket_size`; see [#186](https://github.com/barrust/pyprobables/pull/186)
* Fix: `CountMinSketch.remove` (or a later `add`) took a count at the int32 limit back to a finite, wrong count, so an element that was still in the sketch could be reported as missing; it now stays at the limit, as in `join` and the C library; see [issue #192](https://github.com/barrust/pyprobables/issues/192)
* `BloomFilterOnDisk` can be used in a `with` statement: it is closed, writing it to disk, when the block ends, even after an exception
* Tests: the suite passes on Windows: temporary files are closed before they are opened again by name, and on-disk filters are closed before their files are removed; see [#190](https://github.com/barrust/pyprobables/pull/190); thanks [Sharath1036](https://github.com/Sharath1036)
* Docs: `CountingCuckooFilter` documents its `filepath` and `hash_function` arguments; see [#195](https://github.com/barrust/pyprobables/pull/195); thanks [chang-pro](https://github.com/chang-pro)

### Version 0.7.3

* Supported Python versions are now 3.11 to 3.15; Python 3.10 reached end of life in October 2026; see [#179](https://github.com/barrust/pyprobables/pull/179)
* `CuckooFilter` and `CountingCuckooFilter`: fix keys with a fingerprint of 0 being lost on export and load; a fingerprint of 0 is now stored as 1. A filter pickled (not exported) by an earlier version can stop finding such keys; see [#172](https://github.com/barrust/pyprobables/pull/172); thanks [bardrop](https://github.com/bardrop)
* Fix: constructors given an existing file under `~` built an empty object instead of loading it; see [#174](https://github.com/barrust/pyprobables/pull/174)
* Fix: `BloomFilter.export_c_header` did not expand `~`; see [#175](https://github.com/barrust/pyprobables/pull/175)
* Documentation: fix examples that did not run, install instructions, and docstrings; `HeavyHitters` and `StreamThreshold` exports keep only the counts, not the tracked elements; see [#178](https://github.com/barrust/pyprobables/pull/178) and [#180](https://github.com/barrust/pyprobables/pull/180); thanks [M-Colley](https://github.com/M-Colley)
* Clearer error messages: "Insufficient parameters", "unsupported action", and "Bitarray size must be at least 1"
* Lint and format with ruff instead of black and flake8; see [#179](https://github.com/barrust/pyprobables/pull/179)

### Version 0.7.2

* `HyperLogLog` and `HyperLogLogPlusPlus`; see [#150](https://github.com/barrust/pyprobables/pull/150)
  * Add `HyperLogLog` and `HyperLogLogPlusPlus` (bias correction and optional sparse mode) with merge, export, and load
  * Exports start with a magic value and format version
* `BloomFilter` and variants; see [#158](https://github.com/barrust/pyprobables/pull/158)
  * Fix: `BloomFilterOnDisk` lost `elements_added` when reopened
  * Fix: `CountingBloomFilter` remove/add overflow on repeated indexes, `check_alt()` hash count, and fullness in `__str__`
  * Fix: `RotatingBloomFilter` stopped rotating
  * Fix: `BloomFilterOnDisk.export` raised for its own file given as a relative path, and for `~` paths; see [#169](https://github.com/barrust/pyprobables/pull/169)
  * Faster union, intersection, Jaccard index, element estimate, clear, and on-disk add
  * Fix: union, intersection, and Jaccard index accepted a `CountingBloomFilter`, raising `OverflowError` or giving wrong results; they now raise `TypeError`; see [#166](https://github.com/barrust/pyprobables/pull/166); thanks [chenyangsu](https://github.com/chenyangsu)
* `CountMinSketch` and variants; see [#160](https://github.com/barrust/pyprobables/pull/160)
  * Fix: `CountMeanSketch` and `CountMeanMinSketch` loaded as a `CountMinSketch`
  * Fix: `join()` lost saturation; mean-min query with a width of 1; negative counts overflowed
  * Fix: invalid parameters raise `InitializationError`
  * Faster `clear()` and `HeavyHitters`
* `QuotientFilter`: fix removed elements still counted, and removal from a full filter; see [#157](https://github.com/barrust/pyprobables/pull/157); thanks [bardrop](https://github.com/bardrop)
* `QuotientFilter`: add `clear()` and `len()`; fix `validate_metadata()`, hashes wider than 32 bits, expanding on a duplicate add, and expanding resetting `max_load_factor`; store remainders in half the memory; validate `max_load_factor`; see [#163](https://github.com/barrust/pyprobables/pull/163)
* Add `CountingQuotientFilter`, which counts how many times each element was added and stores the counts in the filter's slots, based on the counting quotient filter (Pandey et al., SIGMOD 2017); see [#165](https://github.com/barrust/pyprobables/pull/165)
* `QuotientFilter`: a quotient that is not an integer raises `QuotientFilterError`; see [#165](https://github.com/barrust/pyprobables/pull/165)
* Deprecated: `QuotientFilter.num_elements` (the number of slots) will be removed in 0.8.0; use `size`, or `len()` for the number of elements
* Faster default hash: `default_fnv_1a` hashes all depths in one pass, same values; see [#161](https://github.com/barrust/pyprobables/pull/161)
* Replace the deprecated `collections.abc.ByteString`, which warns on import in Python 3.15; fix `CuckooFilter.frombytes` with a `bytearray`; see [#162](https://github.com/barrust/pyprobables/pull/162)

### Version 0.7.1

* `Cuckoo Filter`
  * Implement rewind for both regular and counting; see [#149](https://github.com/barrust/pyprobables/pull/149); thanks [mayur-dhavan](https://github.com/mayur-dhavan)
  * `CountingCuckooFilter`: Increment Elements Added by number of elements inserted
* `CountingBloomFilter`
  * Fix: CountingBloomFilter union/intersection overflow on large counts; see [#153](https://github.com/barrust/pyprobables/pull/153); thanks [alibb007](https://github.com/alibb007)
### Version 0.7.0

***Breaking Changes***
Minor breaking changes; mismatched Bloom filters raise a `SimilarityError` instead of returning `None`

* `BitArray`
  * Add ability to read and write as bytes
  * Add abilitt to export
* Updated typing to be more consistent and correct
* Drop python 3.9 support

### Version 0.6.2

* `BloomFilterOnDisk`
  * Fix `FileNotFound` exception; see [issue #131](https://github.com/barrust/pyprobables/issues/131)
* Additional tests for `QuotientFilter` and `ExpandingBloomFilter`
* Drop python 3.8 support
* Add python 3.14 support

### Version 0.6.1

* `QuotientFilter`:
  * Add ability to get hashes from the filter either as a list, or as a generator
  * Add quotient filter expand capability, auto and on request
  * Add QuotientFilterError exception
  * Add merge functionality
  * Add retrieve hashes from the filter
  * Add resize filter, automatically or programatically
  * Add merging two filters into one
  * Add removal of an element from the filter
* `Count-Min Sketch`:
  * Fix bug in elements added calculation when joining Count-Min Sketches; see [PR #119](https://github.com/barrust/pyprobables/pull/119); Thanks [@cunla](https://github.com/cunla)

### Version 0.6.0

* Add `QuotientFilter` implementation; [see issue #37](https://github.com/barrust/pyprobables/issues/37)
* Add `bitarray` implementation
* Bitwise operations in lieu of modulo calculations

### Version 0.5.9

* Add `py.typed` files so that mypy will find type annotations
* Drop support for python `3.6` and `3.7`

### Version 0.5.8

* Make the `mmap` utility class windows compatible; see [PR #160](https://github.com/barrust/pyprobables/pull/106); Thanks [@leonhma](https://github.com/leonhma)

### Version 0.5.7

* Update Build System and update project metadata
* Better support for `resolve_path` in passed filenames
* Remove Python 3.5 support
* Pylint inspired updates

### Version 0.5.6

* Bloom Filters:
  * Fix for `ValueError` exception when using `estimate_elements()` when all bits are set
* Add Citation file

### Version 0.5.5

* Bloom Filters:
  * Re-implemented the entire Bloom Filter data structure to reduce complexity and code duplication
* Removed un-unsed imports
* Removed unnecessary casts
* Pylint Requested Style Changes:
  * Use python 3 `super()`
  * Use python 3 classes
* Remove use of temporary variables if possible and still clear

### Version 0.5.4

* All Probablistic Data Structures:
  * Added ability to load each `frombytes()`
  * Updated underlying data structures of number based lists to be more space and time efficient; see [Issue #60](https://github.com/barrust/pyprobables/issues/60)
* Cuckoo Filters:
  * Added `fingerprint_size_bits` property
  * Added `error_rate` property
  * Added ability to initialize based on error rate
* Simplified typing
* Ensure all `filepaths` can be `str` or `Path`

### Version 0.5.3

* Additional type hinting
* Improved format parsing and serialization; [see PR#81](https://github.com/barrust/pyprobables/pull/81). Thanks [@KOLANICH](https://github.com/KOLANICH)
* Bloom Filters
  * Added `export_to_hex` functionality for Bloom Filters on Disk
  * Export as C header (**\*.h**) for Bloom Filters on Disk and Counting Bloom Filters
* Added support for more input types for exporting and loading of saved files

### Version 0.5.2

* Add ability to hash bytes along with strings
* Make all tests files individually executable from the CLI. Thanks [@KOLANICH](https://github.com/KOLANICH)
* Added type hints

### Version 0.5.1

* Bloom Filter:
  * Export as a C header (**\*.h**)
* Count-Min Sketch
  * Add join/merge functionality
* Moved testing to use `NamedTemporaryFile` for file based tests

### Version 0.5.0

* ***BACKWARD INCOMPATIBLE CHANGES***
  * **NOTE:** Breaks backwards compatibility with previously exported blooms, counting-blooms, cuckoo filter, or count-min-sketch files using the default hash!
  * Update to the FNV_1a hash function
  * Simplified the default hash to use a seed value
* Ensure passing of depth to hashing function when using `hash_with_depth_int` or `hash_with_depth_bytes`

## Version 0.4.1

* Resolve [issue 57](https://github.com/barrust/pyprobables/issues/57) where false positive rate not stored / used the same in some instances

## Version 0.4.0

* Remove **Python 2.7** support

### Version 0.3.2

* Fix `RotatingBloomFilter` to keep information on number of elements inserted when exported and loaded. [see PR #50](https://github.com/barrust/pyprobables/pull/50) Thanks [@dvolker48](https://github.com/volker48)

### Version 0.3.1

* Add additional **slots**
* Very minor improvement to the hashing algorithm

### Version 0.3.0

* Bloom Filters:
  * Import/Export of Expanding and Rotating Bloom Filters
  * Fix for importing standard Bloom Filters

### Version 0.2.6

* Bloom Filters:
  * Addition of a Rotating Bloom Filter

### Version 0.2.5

* Bloom Filters:
  * Addition of an Expanding Bloom Filter

### Version 0.2.0

* Use **slots**

### Version 0.1.4

* Drop support for python 3.3
* Ensure passing parameters correctly to parent classes

### Version 0.1.3

* Better parameter validation
* Cuckoo Filters:
  * Support passing different hash function
  * Support for different fingerprint size
* Utility to help generate valid hashing strategies using decorators
  * hash_with_depth_bytes
  * hash_with_depth_int
* Updated documentation

### Version 0.1.2

* Counting Cuckoo Filter
  * Basic functionality: add, remove, check
  * Expand
  * Import / Export
* Fix and tests for utility functions
* Fix package build

### Version 0.1.1

* CuckooFilter
  * Import / Export functionality
  * Enforce single insertion per key
  * Auto expand when insertion failure OR when called to do so (settable)

### Version 0.1.0

* Cuckoo Filter
  * Added basic Cuckoo Filter code

### Version 0.0.8

* Counting Bloom Filter
  * Estimate unique elements added
  * Union
  * Intersection
  * Jaccard Index

### Version 0.0.7

* Counting Bloom Filter
  * Fix counting bloom hex export / import
  * Fix for overflow issue in counting bloom export
  * Added ability to remove from counting bloom
* Count-Min Sketch
  * Fix for not recording large numbers of inserts and deletions correctly

### Version 0.0.6

* Probabilistic data structures added:
  * Counting Bloom Filter
* Minor code clean-up
* Re-factored Bloom Filters

### Version 0.0.5

* Better on-line documentation
* Changed access to some public functions

### Version 0.0.4

* Probabilistic data structures:
  * Bloom Filter
  * Bloom Filter (on disk)
  * Count-Min Sketch
  * Count-Mean Sketch
  * Count-Mean-Min Sketch
  * Heavy Hitters
  * Stream Threshold
* Import and export of each
