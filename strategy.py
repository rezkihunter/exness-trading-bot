from dataclasses import dataclass


def sma(values: list[float], n: int) -> float | None:
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def ema(values: list[float], n: int) -> float | None:
    if len(values) < n:
        return None
    k = 2 / (n + 1)
    e = sum(values[:n]) / n
    for v in values[n:]:
        e = v * k + e * (1 - k)
    return e


@dataclass
class Signal:
    action: str  # buy/sell/hold
    reason: str


def ema_crossover(closes: list[float], fast: int = 9, slow: int = 21) -> Signal:
    if len(closes) < slow + 2:
        return Signal("hold", "not_enough_candles")
    prev_fast = ema(closes[:-1], fast)
    prev_slow = ema(closes[:-1], slow)
    cur_fast = ema(closes, fast)
    cur_slow = ema(closes, slow)
    if None in (prev_fast, prev_slow, cur_fast, cur_slow):
        return Signal("hold", "ema_unavailable")
    # cross up
    if prev_fast <= prev_slow and cur_fast > cur_slow:
        return Signal("buy", f"ema_cross_up fast={cur_fast:.5f} slow={cur_slow:.5f}")
    # cross down
    if prev_fast >= prev_slow and cur_fast < cur_slow:
        return Signal("sell", f"ema_cross_down fast={cur_fast:.5f} slow={cur_slow:.5f}")
    return Signal("hold", f"no_cross fast={cur_fast:.5f} slow={cur_slow:.5f}")
