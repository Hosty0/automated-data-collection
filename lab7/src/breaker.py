"""Предохранитель: один экземпляр на домен и один воркер."""
import time


class Breaker:
    def __init__(self, threshold=2, pause=15):
        self.threshold = threshold
        self.pause = pause
        self.state = 'closed'
        self.failures = 0
        self.until = 0
        self.activations = 0

    def allow(self):
        if self.state == 'open' and time.monotonic() >= self.until:
            self.state = 'half-open'
        return self.state != 'open'

    def observe(self, failed):
        if not failed:
            self.state = 'closed'
            self.failures = 0
            return
        self.failures += 1
        if self.state == 'half-open' or self.failures >= self.threshold:
            self.state = 'open'
            self.until = time.monotonic() + self.pause
            self.activations += 1
