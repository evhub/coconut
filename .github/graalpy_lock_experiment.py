"""Temporary: find which locking pattern hangs on GraalPy (see the GraalPy job in run-tests.yml).

Each variant has NUM_THREADS threads read items from one shared, cached source the way Coconut's
reiterable does. Run with no arguments to run every variant in its own process with a timeout."""

import subprocess
import sys
import threading
import time

NUM_THREADS = 8
NUM_ITEMS = 500


def source_gen(sleep):
    for i in range(NUM_ITEMS):
        if sleep is not None:
            time.sleep(sleep)
        yield i


def run_threads(func, num_threads=NUM_THREADS):
    start = threading.Event()
    results = [None] * num_threads

    def run(ind):
        start.wait()
        results[ind] = func()
    threads = [threading.Thread(target=run, args=(ind,)) for ind in range(num_threads)]
    for thread in threads:
        thread.start()
    start.set()
    for thread in threads:
        thread.join()
    assert results == [list(range(NUM_ITEMS))] * num_threads, results


class Cached(object):
    """Like reiterable: a cache of items from source, advanced under lock."""

    def __init__(self, source, lock, use_with=True):
        self.source = source
        self.cache = []
        self.lock = lock
        self.use_with = use_with

    def iter_cache(self):
        cache = self.cache
        lock = self.lock
        ind = 0
        while True:
            if ind < len(cache):
                yield cache[ind]
                ind += 1
                continue
            if self.use_with:
                with lock:
                    if ind < len(cache):
                        continue
                    if self.source is None:
                        return
                    item = next(self.source, None)
                    if item is None:
                        self.source = None
                        return
                    cache.append(item)
            else:
                lock.acquire()
                try:
                    if ind < len(cache):
                        continue
                    if self.source is None:
                        return
                    item = next(self.source, None)
                    if item is None:
                        self.source = None
                        return
                    cache.append(item)
                finally:
                    lock.release()
            yield item
            ind += 1

    def __iter__(self):
        return self.iter_cache()


class CondCached(object):
    """Advances source outside the lock, with a Condition for the other threads to wait on."""

    def __init__(self, source):
        self.source = source
        self.cache = []
        self.cond = threading.Condition(threading.Lock())
        self.producing = False

    def __iter__(self):
        ind = 0
        while True:
            if ind < len(self.cache):
                yield self.cache[ind]
                ind += 1
                continue
            with self.cond:
                while self.producing and ind >= len(self.cache):
                    self.cond.wait()
                if ind < len(self.cache):
                    continue
                if self.source is None:
                    return
                self.producing = True
            try:
                item = next(self.source, None)
            finally:
                with self.cond:
                    if item is None:
                        self.source = None
                    else:
                        self.cache.append(item)
                    self.producing = False
                    self.cond.notify_all()
            if item is None:
                return


def plain(lock):
    """No generators: each thread takes the lock and sleeps in it."""

    def func():
        out = []
        for i in range(NUM_ITEMS):
            with lock:
                time.sleep(0)
            out.append(i)
        return out
    run_threads(func)


VARIANTS = {
    "rlock_with_sleep0": lambda: run_threads(lambda c=Cached(source_gen(0), threading.RLock()): list(c)),
    "lock_with_sleep0": lambda: run_threads(lambda c=Cached(source_gen(0), threading.Lock()): list(c)),
    "rlock_with_nosleep": lambda: run_threads(lambda c=Cached(source_gen(None), threading.RLock()): list(c)),
    "rlock_with_sleep_1ms": lambda: run_threads(lambda c=Cached(source_gen(0.001), threading.RLock()): list(c)),
    "rlock_explicit_sleep0": lambda: run_threads(lambda c=Cached(source_gen(0), threading.RLock(), use_with=False): list(c)),
    "rlock_with_sleep0_2threads": lambda: run_threads(lambda c=Cached(source_gen(0), threading.RLock()): list(c), num_threads=2),
    "condition_sleep0": lambda: run_threads(lambda c=CondCached(source_gen(0)): list(c)),
    "plain_rlock_sleep0": lambda: plain(threading.RLock()),
    "plain_lock_sleep0": lambda: plain(threading.Lock()),
}


if __name__ == "__main__":
    if len(sys.argv) > 1:
        start = time.time()
        VARIANTS[sys.argv[1]]()
        print("ok in %.2fs" % (time.time() - start))
    else:
        print(sys.version)
        for name in VARIANTS:
            try:
                out = subprocess.run([sys.executable, __file__, name], capture_output=True, text=True, timeout=60)
                result = (out.stdout + out.stderr).strip().splitlines()[-1:] or ["exit %d" % out.returncode]
            except subprocess.TimeoutExpired:
                result = ["TIMED OUT after 60s"]
            print("%s: %s" % (name, result[0]))
