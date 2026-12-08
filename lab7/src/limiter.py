"""Ограничитель скорости одного домена."""
import random
import time


class Limiter:
    def __init__(self, rate=0.5, burst=1, crawl=0):
        self.rate = rate
        self.burst = burst
        self.tokens = burst
        self.updated = time.monotonic()
        self.last = 0
        self.delay = 0
        self.crawl = crawl

    def acquire(self, deadline=float('inf')):
        # Джиттер выбирается один раз на запрос.
        interval = max(self.crawl, self.delay, 1 / self.rate)
        interval *= random.uniform(1.2, 1.3)
        while True:
            now = time.monotonic()
            self.tokens = min(self.burst, self.tokens + (now - self.updated) * self.rate)
            self.updated = now
            wait = max(0, (1 - self.tokens) / self.rate, self.last + interval - now)
            if now + wait >= deadline:
                return False
            if wait <= 0:
                self.tokens -= 1
                self.last = now
                return True
            time.sleep(wait)

    def observe(self, seconds, status):
        # Сглаженная оценка задержки
        self.delay = 0.7 * self.delay + 0.3 * seconds * 2
        if status in (429, 503):
            self.delay = max(2, self.delay * 2)
