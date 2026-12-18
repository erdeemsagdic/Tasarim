"""Hatalı deneme sınırlayıcı (parola ve katılım kodu tahminine karşı).

Sızma testinde 30 hatalı parola ve 30 rastgele katılım kodu denemesinin hiçbirinin engellenmediği
görüldü. Sınırlayıcı süreç belleğinde çalışır; tek sunucu süreci için yeterlidir. Çok süreçli
dağıtımda ortak bir depo (ör. Redis) kullanılmalıdır.
"""
import threading
import time

from fastapi import HTTPException, status


class AttemptLimiter:
    def __init__(self, max_failures: int, window_s: float, clock=time.monotonic):
        self.max_failures, self.window_s, self._clock = max_failures, window_s, clock
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        times = [t for t in self._fails.get(key, []) if now - t < self.window_s]
        if times:
            self._fails[key] = times
        else:
            self._fails.pop(key, None)
        return times

    def check(self, key: str) -> None:
        """Sınır aşıldıysa 429 fırlatır (kalan bekleme süresiyle)."""
        with self._lock:
            now = self._clock()
            times = self._recent(key, now)
            if len(times) >= self.max_failures:
                wait = int(self.window_s - (now - times[0])) + 1
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                    f"Çok fazla hatalı deneme. {max(1, wait // 60)} dakika sonra tekrar deneyin.",
                                    headers={"Retry-After": str(wait)})

    def fail(self, key: str) -> None:
        with self._lock:
            now = self._clock()
            self._recent(key, now)
            self._fails.setdefault(key, []).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)
