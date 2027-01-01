.. _api:

pyprobables API
====================

Here you can find the full developer API for the pyprobables project.
pyprobables provides a suite of probabilistic data-structures to be used
in data analytics and data science projects.


Data Structures and Classes
============================

Bloom Filters
-------------

Bloom Filters are a class of probabilistic data structures used for set
operations. Bloom Filters guarantee a zero percent false negative rate
and a predetermined false positive rate. Once the number of elements inserted
exceeds the estimated elements, the false positive rate will increase over the
desired amount.

`Further Reading <https://en.wikipedia.org/wiki/Bloom_filter>`__


.. _BloomFilterAnchor:

BloomFilter
+++++++++++++++++++++++++++++++

.. autoclass:: probables.BloomFilter
    :members:
    :inherited-members:


BloomFilterOnDisk
+++++++++++++++++++++++++++++++

.. autoclass:: probables.BloomFilterOnDisk
    :members:

For more information of all methods and properties, see `BloomFilter`_.

ExpandingBloomFilter
+++++++++++++++++++++++++++++++

.. autoclass:: probables.ExpandingBloomFilter
    :members:

RotatingBloomFilter
+++++++++++++++++++++++++++++++

.. autoclass:: probables.RotatingBloomFilter
    :members:
    :inherited-members:

CountingBloomFilter
+++++++++++++++++++++++++++++++

.. autoclass:: probables.CountingBloomFilter
    :members:
    :inherited-members:


Cuckoo Filters
--------------

Cuckoo filters are a space efficient data structure that supports set
membership testing. Cuckoo filters support insertion, deletion, and lookup of
elements with low overhead and few false positive results. The name is derived
from the `cuckoo hashing <https://en.wikipedia.org/wiki/Cuckoo_hashing>`__
strategy used to resolve conflicts.

`Further Reading <https://www.cs.cmu.edu/~dga/papers/cuckoo-conext2014.pdf>`__

CuckooFilter
+++++++++++++++++++++++++++++++
.. autoclass:: probables.CuckooFilter
    :members:

CountingCuckooFilter
+++++++++++++++++++++++++++++++
.. autoclass:: probables.CountingCuckooFilter
    :members:
    :inherited-members:


Count-Min Sketches
------------------

Count-Min Sketches, and its derivatives, are good for estimating the number of
occurrences of an element in streaming data while not needing to retain all the
data elements. The result is a probabilistic count of elements inserted into
the data structure. It will always provide the **maximum** number of times a
data element was encountered. Notice that the result may be **more** than the
true number of times it was inserted, but never fewer.

`Further Reading <https://en.wikipedia.org/wiki/Count%E2%80%93min_sketch>`__


CountMinSketch
+++++++++++++++++++++++++++++++

.. autoclass:: probables.CountMinSketch
    :members:


CountMeanSketch
+++++++++++++++++++++++++++++++

.. autoclass:: probables.CountMeanSketch
    :members:

For more information of all methods and properties, see `CountMinSketch`_.


CountMeanMinSketch
+++++++++++++++++++++++++++++++

.. autoclass:: probables.CountMeanMinSketch
    :members:

For more information of all methods and properties, see `CountMinSketch`_.


HeavyHitters
+++++++++++++++++++++++++++++++

.. autoclass:: probables.HeavyHitters
    :members:

For more information of all methods and properties, see `CountMinSketch`_.


StreamThreshold
+++++++++++++++++++++++++++++++

.. autoclass:: probables.StreamThreshold
    :members:

For more information of all methods and properties, see `CountMinSketch`_.

HyperLogLog
------------------

HyperLogLog is a probabilistic data structure for estimating the number of
distinct values observed in a stream without retaining the full set of inputs.

`Further Reading <https://en.wikipedia.org/wiki/HyperLogLog>`__

Serialized HyperLogLog data uses standard little-endian fields without native
alignment. Each export starts with a magic value and format version: `PHLL`
version 1 for HyperLogLog and `HLPP` version 3 for HyperLogLog++. The
HyperLogLog++ format stores its settings (bias correction, sparse mode, and
sparse threshold); in sparse mode it stores each entry as an unsigned 32-bit
integer holding the register index at precision 25 and its rank.

HyperLogLog
++++++++++++++++++++++++++++++

.. autoclass:: probables.HyperLogLog
    :members:

HyperLogLogPlusPlus
++++++++++++++++++++++++++++++

.. autoclass:: probables.HyperLogLogPlusPlus
    :members:

QuotientFilter
------------------

Quotient filters are an approximate membership query filter (AMQ) that is
space efficient, with no false negatives and a probabilistic false positive
rate. Unlike Bloom filters, the quotient filter only requires a single hash of
the element to insert. The upper **q** bits of a 32-bit hash denote the location
within the filter while the lower **r** bits (32 - q) are stored in the filter.

Quotient filters provide some useful benefits over Bloom filters including:

* Merging of two filters (not union)
* Resizing of the filter
* Ability to remove elements

A few things to keep in mind:

* The filter mixes the hash (the default is the 64 bit ``fnv_1a``), as HyperLogLog
  does, then uses its lower 32 bits, so any hash function spreads elements evenly.
  A check only matches when all 32 bits match, so the false positive rate is about
  ``elements_added / 2**32``.
  It cannot be configured, and it does not change when the filter expands (each
  expansion moves one bit from the remainder to the quotient).
* Each hash is stored once. Removing an element also removes any other element
  with the same 32-bit hash, which then becomes a false negative; the chance of
  this is about ``elements_added / 2**32``.
* The largest filter has a quotient of 31 (2**31 slots).
* Both quotient filters use the rank-and-select layout of Pandey, Bender,
  Johnson, and Patro,
  `A General-Purpose Counting Filter: Making Every Bit Count <https://doi.org/10.1145/3035918.3035963>`__
  (SIGMOD 2017): each slot takes its remainder plus about 2.25 bits, in memory and
  in an export. Runs that reach past the last slot continue into a few extra slots
  instead of wrapping around to the start.
* ``export()`` writes the filter to a file or file object, and ``filepath=`` or
  ``frombytes()`` loads it; ``QuotientFilterOnDisk`` and
  ``CountingQuotientFilterOnDisk`` keep a filter in such a file and change it in place.

`Further Reading <https://en.wikipedia.org/wiki/Quotient_filter>`__

QuotientFilter
+++++++++++++++++++++++++++++++

.. autoclass:: probables.QuotientFilter
    :members:

QuotientFilterOnDisk
+++++++++++++++++++++++++++++++

.. autoclass:: probables.QuotientFilterOnDisk
    :members:

For more information of all methods and properties, see `QuotientFilter`_.

CountingQuotientFilter
+++++++++++++++++++++++++++++++

A counting quotient filter counts how many times each element was added, and
removing an element subtracts from its count, so elements that share a hash do
not remove each other. Each count is stored in the remainder slots after its
element, so a large count takes a few slots rather than one per copy. It follows
the counting quotient filter of the same paper, and its
`reference implementation <https://github.com/saltsystemslab/cqf>`__.

Like the quotient filter, it uses the lower 32 bits of the hash, so elements
with the same 32-bit hash share a count. The largest filter has a quotient of 30,
since the counts need at least 2 remainder bits. ``load_factor`` is the share of
slots holding remainders or counts.

.. autoclass:: probables.CountingQuotientFilter
    :members:

CountingQuotientFilterOnDisk
+++++++++++++++++++++++++++++++

.. autoclass:: probables.CountingQuotientFilterOnDisk
    :members:

For more information of all methods and properties, see `CountingQuotientFilter`_.


Utilities
------------------

Bitarray
+++++++++++++++++++++++++++++++

.. autoclass:: probables.utilities.Bitarray
    :members:

Exceptions
============================

.. automodule:: probables.exceptions
    :members:


Hashing Functions
============================

.. automodule:: probables.hashes
    :members:


Indices and Tables
============================

* :ref:`home`
* :ref:`quickstart`
* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
