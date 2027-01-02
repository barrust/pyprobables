# PyProbables Changelog

### Version 0.8.0 (unreleased)

***Rebuild required***
* Cuckoo filters use a new layout and export format; exports from earlier versions raise `InitializationError` and must be rebuilt
* Bloom filters, Count-Min Sketches and HyperLogLogs holding non-ASCII text keys: FNV-1a (`fnv_1a`, `fnv_1a_32`, `default_fnv_1a`) hashes text as UTF-8, matching the C libraries; see the README to read older files
* Filters built with `default_md5`, `default_sha256` or `hash_with_depth_bytes` on big-endian machines: digests are now read little-endian everywhere
* `CountingBloomFilter.export_hex()` writes the counts little-endian on every platform (they were in the machine's byte order); hex strings exported on big-endian machines by earlier versions load with the wrong counts
* `QuotientFilter` and `CountingQuotientFilter` mix the hash and default to 64-bit `fnv_1a` (was `fnv_1a_32`), so `get_hashes()` values change; use `key_hash(key)` to get a key's value for the `*_alt` methods

***API changes***
* Only sizing arguments (and `BloomFilterOnDisk`'s `filepath`) are positional; pass everything else by name, e.g. `BloomFilter(est_elements, false_positive_rate, *, filepath=..., hash_function=...)`
* A `filepath` that does not exist, is empty, or is a directory raises `InitializationError` (0.7.x built an empty filter or sketch from the sizes given)
* Bloom filter `est_elements` must be an integer; `ExpandingBloomFilter` and `RotatingBloomFilter` require `est_elements` and `false_positive_rate` unless loading a file
* `BloomFilterOnDisk` opens an existing file instead of overwriting it, and no longer takes `hex_string`
* The pre-hashed argument of the `*_alt` methods of HyperLogLog and the quotient filters is named `hash_value`
* Count-Min Sketch `query_type` accepts only `'min'` (or `None`), `'mean'` and `'mean-min'`, in any case
* Count-Min Sketch mean and mean-min estimates match the C library: they round toward zero, are clamped to the int32 range, and no longer return 0 early for empty bins, so a key that was never added can have a negative mean-min estimate
* Count-Min Sketch `in` is true only when the estimated count is positive (a negative estimate was `in`)
* Negative counts raise in `HeavyHitters.add` and `CountingBloomFilter.add`/`remove`
* `estimate_elements()` returns `UINT64_T_MAX` instead of -1 when every bit is set
* `HyperLogLog.merge` and `HyperLogLogPlusPlus.merge` compare the hashes the registers are built from: a hash that gives the same registers as the default (such as `fnv_1a`) now merges, and one that is mixed differently (such as a wrapper around `hll_hash64`) raises `SimilarityError` instead of double counting.
* Functions wrapped with `hash_with_depth_bytes` or `hash_with_depth_int` (including `default_md5` and `default_sha256`) encode text like the other hashes, so a lone surrogate no longer raises; they raise `ValueError` for a negative depth and return no hashes for a depth of 0
* `QuotientFilter.num_elements` is removed; use `len()`
* `QuotientFilter.remove()` returns whether the element was removed (was `None`)
* `QuotientFilter.merge` and `CountingQuotientFilter.merge` raise `SimilarityError` when the hash functions differ, like the other structures (was `QuotientFilterError`)
* Cuckoo filters: `load_factor` is a property; `len()` is supported; `CountingCuckooFilter.add()`/`remove()` return the count; custom `hash_function`s are called as `hf(key, 0)` and should return 64 bits; `buckets` returns copies, and `CountingCuckooBin.increment()`/`decrement()` are removed

***Cuckoo filter fixes*** ([#154](https://github.com/barrust/pyprobables/issues/154))
* The false positive rate stays within `error_rate` (it reached 0.46 at `error_rate=0.001`), also with short fingerprints: every fingerprint is now equally likely, so `init_error_rate()` may use one more bit
* `add()`, `remove()` and `check()` no longer confuse elements that share a fingerprint, and fingerprints of 0 survive export
* About 1/12 the memory; expansion adds a layer instead of re-inserting; each filter has a random seed; `max_swaps`, `bucket_size` and `expansion_rate` (at 16) are capped, and exports whose tables could not come from expanding a filter are rejected
* The export keeps `auto_expand` and `expansion_rate`; a reloaded filter always expanded, by 2

### Version 0.7.5

* Add `hashes.default_blake2b`, a BLAKE2b hash for Bloom filters and Count-Min Sketches
* Fix: `QuotientFilter.merge` checks that the new elements fit before adding any, so a failed merge leaves the filter unchanged (it was partly merged), and `resize()` ends at the quotient asked for (a shrink with `auto_expand` expanded again)
* Fix: `BloomFilterOnDisk`: setting `elements_added` writes it to the file, as `add` does, so `bytes()` and the file are current
* `StreamThreshold.meets_threshold` is documented as a snapshot: each key's count from when it was last added or removed; other keys that share its bins can change its estimate since, so use `check(key)` for the current one
* Fix: every `frombytes` accepts a `memoryview` of any format, such as `memoryview(data).cast("i")`; it measured the data in items instead of bytes, so such a view was rejected or raised `struct.error`
* Fix: infinite or NaN sizes and error rates raise `InitializationError` in the Bloom filters, Count-Min Sketches and cuckoo filters; they raised `OverflowError` or `ValueError`, and a Count-Min Sketch with an infinite `error_rate` was built with a width of 0
* Fix: `RotatingBloomFilter` requires a `max_queue_size` of at least 1; since 0.7.4 trims the queue to it, 0 or less dropped every Bloom Filter and `add` raised `IndexError` (0.7.3 treated 0 as 1)
* Fix: `Bitarray.from_bytes` raises `ValueError` for data that is not a bitarray, before allocating; a crafted size made 9 bytes allocate 1 GiB, and a short or mismatched input raised `struct.error` or built a broken object
* Fix: an empty file or a directory as `filepath` is treated like a missing file; it raised `ValueError` or `IsADirectoryError` from the memory map and left the file open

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
