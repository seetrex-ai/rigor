"""Run one part of a test folder, so that CI can share a slow folder between machines.

    python tests/run_part.py <part> <parts> <folder>

The tests are the ones 'python -m unittest discover -s <folder>' finds, in the same order;
part 1 of 2 takes the first, the third, the fifth... and part 2 the rest, so every test is
in exactly one part whatever is added or renamed.
"""
import sys, unittest


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def select(suite, part, parts):
    if not 1 <= part <= parts:
        raise ValueError("part %d of %d does not exist" % (part, parts))
    return list(flatten(suite))[part - 1::parts]


def main(argv):
    part, parts, folder = int(argv[0]), int(argv[1]), argv[2]
    loader = unittest.TestLoader()
    tests = select(loader.discover(folder), part, parts)
    print("part %d of %d of %s: %d tests" % (part, parts, folder, len(tests)), flush=True)
    if not tests:
        return 1  # an empty part would pass without having tested anything
    # Loading errors fail in every part, not only in the one their placeholder falls into.
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests))
    return 0 if result.wasSuccessful() and not loader.errors else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
