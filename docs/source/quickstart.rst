.. _quickstart:

Quickstart
==========================


Install
+++++++++++++++++++++++++++++++

The easiest method of installing pyprobables is by using the pip package
manager:

Pip Installation:

::

    $ pip install pyprobables


API Documentation
+++++++++++++++++++++++++++++++

The full API documentation for the pyprobables package:  :ref:`api`

Example Usage
+++++++++++++++++++++++++++++++

Bloom Filters
-------------

Bloom Filters provide set operations of large datasets while being small in
memory footprint. They provide a zero percent false negative rate and a
predetermined, or desired, false positive rate.
`more information <https://en.wikipedia.org/wiki/Bloom_filter>`__


Import, Initialize, and Train
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python

    >>> from probables import (BloomFilter)
    >>> blm = BloomFilter(est_elements=1000000, false_positive_rate=0.05)
    >>> with open('war_and_peace.txt', 'r') as fp:
    >>>     for line in fp:
    >>>         for word in line.split():
    >>>             blm.add(word.lower())  # add each word to the bloom filter!
    >>> # end reading in the file


Query the Bloom Filter
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python

    >>> words_to_check = ['step', 'borzoi', 'diametrically', 'fleches', 'rain']
    >>> for word in words_to_check:
    >>>     blm.check(word)


Export the Bloom Filter
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python

    >>> blm.export('war_and_peace_bloom.blm')


Import a Bloom Filter
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python

    >>> blm2 = BloomFilter(filepath='war_and_peace_bloom.blm')
    >>> print(blm2.check('sutler'))


Other Bloom Filters
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Bloom Filter on Disk
"""""""""""""""""""""""""""""""""""""""""""""""

The **Bloom Filter on Disk** is a specialized version of the standard
Bloom Filter that is run directly off of disk instead of in memory. This
can be useful for very large Bloom Filters or when needing to access many
Blooms that are exported to file.


Expanding Bloom Filter
"""""""""""""""""""""""""""""""""""""""""""""""

The **Expanding Bloom Filter** is a specialized version of the standard
Bloom Filter that automatically grows to ensure that the desired false positive
rate is not exceeded. This is ideal for situations that it is a wild guess to
determine the number of elements that will be added.


Rotating Bloom Filter
"""""""""""""""""""""""""""""""""""""""""""""""

The **Rotating Bloom Filter** is a specialized version of the standard
Bloom Filter that rolls off earlier entries into the filter as they become more
stale. The popping of the queue can be done either programmatically or
automatically.


Counting Bloom Filter
"""""""""""""""""""""""""""""""""""""""""""""""

**Counting Bloom Filters** are another specialized version of the standard
Bloom Filter. Instead of using a bit array to track added elements, a
Counting Bloom uses integers to track the number of times the element has
been added.


Count-Min Sketch
-----------------

Count-Min Sketches, and its derivatives, are good for counting the number of
occurrences of an element in streaming data while not needing to retain all the
data elements. The result is a probabilistic count of elements inserted into
the data structure. It will always provide a **maximum** number of times
encountered. Notice that the result may be **more** than the true number
of times it was inserted, but never fewer.
`more information <https://en.wikipedia.org/wiki/Count%E2%80%93min_sketch>`__


Import, Initialize, and Train
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python

    >>> from probables import (CountMinSketch)
    >>> cms = CountMinSketch(width=100000, depth=5)
    >>> with open('war_and_peace.txt', 'r') as fp:
    >>>     for line in fp:
    >>>         for word in line.split():
    >>>             cms.add(word.lower())  # add each to the count-min sketch!


Query the Count-Min Sketch
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python

    >>> words_to_check = ['step', 'borzoi', 'diametrically', 'fleches', 'rain']
    >>> for word in words_to_check:
    >>>     print(cms.check(word))  # prints: 80, 17, 1, 20, 25


Export Count-Min Sketch
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python

    >>> cms.export('war_and_peace.cms')


Import a Count-Min Sketch
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python

    >>> cms2 = CountMinSketch(filepath='war_and_peace.cms')
    >>> print(cms2.check('fleches'))  # prints 20


Other Count-Min Sketches
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Count-Mean Sketch and Count-Mean-Min Sketch
"""""""""""""""""""""""""""""""""""""""""""""""

**Count-Mean Sketch** and **Count-Mean-Min Sketch** are identical to the
Count-Min Sketch for the data structure but both differ in the method of
calculating the number of times an element has been inserted. These are
currently supported by specifying at query time which method is desired
or by initializing to the desired class: CountMeanSketch or CountMeanMinSketch.


Heavy Hitters
"""""""""""""""""""""""""""""""""""""""""""""""

**Heavy Hitters** is a version of the Count-Min Sketch that tracks those
elements that are seen most often. Beyond the normal initialization parameters
one only needs to specify the number of heavy hitters to track.

An export saves only the counts, in the same format as the other Count-Min
Sketches; the heavy hitters themselves are not saved. After loading, the list of
heavy hitters is empty and fills again as elements are added.


Stream Threshold
"""""""""""""""""""""""""""""""""""""""""""""""

**Stream Threshold** is another version of the Count-Min Sketch similar to the
Heavy Hitters. The main difference is that there is a threshold for
including an element to be tracked instead of tracking a certain number of
elements.

As with Heavy Hitters, an export saves only the counts; the elements that met
the threshold are not saved and are tracked again as elements are added.


Cuckoo Filters
----------------------------------

Cuckoo Filters are a memory efficient method to approximate set membership.
They allow for the ability to add, remove, and look elements from the set.
They get the name cuckoo filter from the use of the
`cuckoo hashing <https://en.wikipedia.org/wiki/Cuckoo_hashing>`__ strategy.

Import, Initialize, and Train
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> from probables import (CuckooFilter)
    >>> ccf = CuckooFilter(capacity=100000, bucket_size=4, max_swaps=100)
    >>> with open('war_and_peace.txt', 'r') as fp:
    >>>     for line in fp:
    >>>         for word in line.split():
    >>>             ccf.add(word.lower())  # add each to the cuckoo filter!


Query the Cuckoo Filter
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> words_to_check = ['borzoi', 'diametrically', 'fleches', 'rain', 'foo']
    >>> for word in words_to_check:
    >>>     print(ccf.check(word))  # prints: True, True, True, True, False


Export the Cuckoo Filter
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> ccf.export('war_and_peace.cko')


Import a Cuckoo Filter
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> ccf2 = CuckooFilter(filepath='war_and_peace.cko')
    >>> print(ccf2.check('fleches'))  # prints True

Cuckoo Filters based on Error Rate
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
To use error rate to initialize a Cuckoo Filter, there are class methods that can be used.
`init_error_rate()` can be used to initialize a Cuckoo Filter that has not been exported, and
`load_error_rate()` can be used to load in a previously exported Cuckoo Filter that used error rate
to determine the parameters.

.. code:: python3

    >>> cko = CuckooFilter.init_error_rate(0.00001)
    >>> cko.export('war_and_peace.cko')
    >>> ckf = CuckooFilter.load_error_rate(0.00001, 'war_and_peace.cko')

The error rate is an upper bound on the false positive rate of the whole filter, including any
expansions. The first table uses `ceil(log2(4 * bucket_size / error_rate))` bit fingerprints, which
must be 32 bits or fewer (`error_rate >= 3.7e-9` with the default bucket size of 4). The bound
needs a 64 bit `hash_function`, like the default: with a shorter hash the false positive rate cannot
go below about `elements / 2^hash_bits`.

Each filter picks a random seed, saved in its export, that changes the fingerprints and buckets of
elements. Without it, someone who chooses the elements could overload a few buckets and force the
filter to expand while it is nearly empty. Building a filter from the same elements twice gives
different exports. For elements from untrusted sources, a keyed `hash_function` (such as `blake2b`
with a secret key) is stronger.

Expanding Cuckoo Filters
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
A cuckoo filter stores fingerprints, not the elements, so it cannot move its elements into a larger
table. When a filter with `auto_expand=True` is full (or when `expand()` is called), it adds a new,
empty table instead, sized so that the total capacity grows by `expansion_rate`. Each new table uses
a fingerprint one bit longer than the previous one, which keeps the total false positive rate under
`error_rate`. Checks look in every table, so a filter that is sized for its elements up front is
faster than one that has expanded many times.

.. code:: python3

    >>> cko = CuckooFilter.init_error_rate(0.001, capacity=1000)
    >>> for i in range(10000):
    >>>     cko.add(str(i))
    >>> print(cko.layers, cko.capacity)  # prints 3 4000

.. note::
    Starting with version 0.8.0 the cuckoo filters use a new layout and export format. Filters
    exported by earlier versions cannot be loaded and must be rebuilt from the original elements.

Other Cuckoo Filters
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Counting Cuckoo Filter
"""""""""""""""""""""""""""""""""""""""""""""""
The counting cuckoo filter is similar to the standard filter except that it
tracks the number of times a fingerprint has been added to the filter.


HyperLogLog
----------------------------------

HyperLogLog estimates the number of distinct elements in a stream (its
cardinality) using a small, fixed amount of memory, regardless of how many
elements are added. The `precision` sets the number of registers
(`2 ** precision`) and so the accuracy: the standard error is about
`1.04 / sqrt(2 ** precision)`, or 0.8% at the default precision of 14.

Import, Initialize, and Train
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> from probables import HyperLogLog
    >>> hll = HyperLogLog(precision=14)
    >>> with open('war_and_peace.txt', 'r') as fp:
    >>>     for line in fp:
    >>>         for word in line.split():
    >>>             hll.add(word.lower())  # add each word to the HyperLogLog


Query the HyperLogLog
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> print(hll.cardinality())  # the estimated number of distinct words
    >>> print(hll.elements_added)  # the number of words added, including repeats


Merge HyperLogLogs
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
Two HyperLogLogs with the same precision and hash function can be merged; the
result estimates the number of distinct elements added to either one.

.. code:: python3

    >>> first, second = HyperLogLog(precision=14), HyperLogLog(precision=14)
    >>> for i in range(1000):
    >>>     first.add('user-{}'.format(i))
    >>> for i in range(500, 1500):
    >>>     second.add('user-{}'.format(i))
    >>> first.merge(second)
    >>> print(first.cardinality())  # about 1500


Export the HyperLogLog
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> hll.export('war_and_peace.hll')


Import a HyperLogLog
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> hll2 = HyperLogLog(filepath='war_and_peace.hll')
    >>> print(hll2.cardinality())  # the same estimate as before

Exports start with a magic value and format version, so data that is not an
exported HyperLogLog (including a HyperLogLog++ export) raises an
`InitializationError` when loaded.

HyperLogLog++
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
The **HyperLogLog++** (Heule, Nunkesser, and Hall, 2013) improves the estimate
for small and medium cardinalities with empirical bias correction, which is on
by default. It removes the bias the original HyperLogLog has around
`2.5 * 2 ** precision` elements (about +2.4% at precision 14). With
`bias_correction=False` its estimates match the original HyperLogLog.

With `sparse_enabled=True` it starts with the sparse representation from the
paper: it stores only the registers that are set, 4 bytes each, with their index
at precision 25, and estimates with linear counting over those 2 ** 25 registers.
Small cardinalities are then nearly exact (within about 0.01%, compared with about
0.5% for the registers at precision 14), and small sketches are compact (about
4.6 KB in memory with 1,000 elements at precision 14, compared with 16 KB, and a
426 byte export with 100 elements, compared with 16 KB). Once the sparse entries
would use as much memory as the registers (`sparse_threshold` entries, by default
`2 ** precision / 4`), it switches to the registers, converting each entry to the
sketch's precision; from then on the estimates are the same as without sparse mode.

.. code:: python3

    >>> from probables import HyperLogLogPlusPlus
    >>> hllpp = HyperLogLogPlusPlus(precision=14, sparse_enabled=True)
    >>> for i in range(100):
    >>>     hllpp.add('user-{}'.format(i))
    >>> print(hllpp.is_sparse, hllpp.cardinality())  # prints True 100
    >>> hllpp.export('users.hll')
    >>> hllpp2 = HyperLogLogPlusPlus(filepath='users.hll')  # keeps its settings

An export stores the precision, bias correction, and sparse settings, and a
HyperLogLog++ loaded from a file uses them instead of the arguments passed in.


Quotient Filters
----------------

Quotient Filters provide set operations of large datasets while being relatively
small in memory footprint. They provide a zero percent false negative rate and a
small false positive rate.
`more information <https://en.wikipedia.org/wiki/Quotient_filter>`__


Import, Initialize, and Train
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> from probables import QuotientFilter
    >>> qf = QuotientFilter(quotient=22)
    >>> with open('war_and_peace.txt', 'r') as fp:
    >>>     for line in fp:
    >>>         for word in line.split():
    >>>             qf.add(word.lower())  # add each word to the quotient filter!


Query the Quotient Filter
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> words_to_check = ['borzoi', 'diametrically', 'fleches', 'rain', 'foo']
    >>> for word in words_to_check:
    >>>     print(qf.check(word))  # prints: True, True, True, True, False


Export and Import a Quotient Filter
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> qf.export('war_and_peace.qf')
    >>> qf2 = QuotientFilter(filepath='war_and_peace.qf')
    >>> print(qf2.check('fleches'))  # prints True

``QuotientFilterOnDisk`` keeps the filter in that file instead of in memory,
changing it in place; either class can load the file.

.. code:: python3

    >>> from probables import QuotientFilterOnDisk
    >>> with QuotientFilterOnDisk('war_and_peace.qf') as qf3:
    >>>     qf3.add('borodino')


Counting Quotient Filters
-------------------------

Counting Quotient Filters count how many times each element was added, like a
Counting Bloom Filter, and removing an element subtracts from its count. Each
count is stored in the filter's slots after its element, so an element added a
million times takes a few slots, not a million. They are based on the
`counting quotient filter <https://doi.org/10.1145/3035918.3035963>`__ of
Pandey et al.

Import, Initialize, and Train
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> from probables import CountingQuotientFilter
    >>> cqf = CountingQuotientFilter(quotient=22)
    >>> with open('war_and_peace.txt', 'r') as fp:
    >>>     for line in fp:
    >>>         for word in line.split():
    >>>             cqf.add(word.lower())  # count each word

Query the Counting Quotient Filter
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
.. code:: python3

    >>> cqf.check('borzoi')  # how many times it was added; 0 if never
    >>> 'borzoi' in cqf  # True if it was added at least once
    >>> cqf.remove('borzoi')  # subtract one; returns the new count
    >>> len(cqf), cqf.unique_elements  # all the adds, and the distinct words

Add or remove many at once, and merge filters (counts are added):

.. code:: python3

    >>> cqf.add('napoleon', 50)  # returns the new count
    >>> other = CountingQuotientFilter(quotient=20)
    >>> other.add('napoleon', 10)
    >>> cqf.merge(other)
    >>> cqf.check('napoleon')  # 60 more than before

Custom Hashing Functions
----------------------------------
In many instances, to get the best raw performance out of the data structures,
it is wise to use a non pure python hashing algorithm. It is recommended that
one is used that is compiled such as `mmh3 <https://github.com/hajimes/mmh3>`__
or `pyhash <https://github.com/flier/pyfasthash>`__ or even built in
cryptographic hashes.

Some pre-defined hashing strategies are provided that use built in
cryptographic hashes.

To use a pre-defined alternative hashing strategy:

.. code:: python3

    >>> from probables import (BloomFilter)
    >>> from probables.hashes import (default_sha256, default_md5)
    >>> blm = BloomFilter(est_elements=1000, false_positive_rate=0.05,
    ...                   hash_function=default_sha256)
    >>> blm.add('google.com')
    >>> blm.check('facebook.com')  # should return False
    >>> blm.check('google.com')  # should return True

Decorators are provided to help make generating hashing strategies easier.

Defining hashing function using the provided decorators:

.. code:: python3

    >>> import mmh3  # murmur hash 3 implementation (pip install mmh3)
    >>> from probables.hashes import (hash_with_depth_bytes)
    >>> from probables import (BloomFilter)
    >>>
    >>> @hash_with_depth_bytes
    >>> def my_hash(key, depth):
    >>>     return mmh3.hash_bytes(key, seed=depth)
    >>>
    >>> blm = BloomFilter(est_elements=1000, false_positive_rate=0.05, hash_function=my_hash)

.. code:: python3

    >>> import hashlib
    >>> from probables.constants import UINT64_T_MAX
    >>> from probables.hashes import (hash_with_depth_int)
    >>> from probables import (BloomFilter)
    >>>
    >>> @hash_with_depth_int
    >>> def my_hash(key, seed=0, encoding='utf-8'):
    >>>    max64mod = UINT64_T_MAX + 1
    >>>    val = int(hashlib.sha512(key.encode(encoding)).hexdigest(), 16)
    >>>    return val % max64mod
    >>>
    >>> blm = BloomFilter(est_elements=1000, false_positive_rate=0.05, hash_function=my_hash)

Generate completely different hashing strategy

.. code:: python3

    >>> import hashlib
    >>> from probables.constants import UINT64_T_MAX
    >>>
    >>> def my_hash(key, depth, encoding='utf-8'):
    >>>     max64mod = UINT64_T_MAX + 1
    >>>     results = list()
    >>>     for i in range(0, depth):
    >>>         tmp = key[i:] + key[:i]
    >>>         val = int(hashlib.sha512(tmp.encode(encoding)).hexdigest(), 16)
    >>>         results.append(val % max64mod)
    >>>     return results


Indices and Tables
==================

* :ref:`home`
* :ref:`api`
* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
