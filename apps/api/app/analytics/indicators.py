"""Pure technical indicator functions over chronologically ordered numeric series."""

import math
from collections.abc import Sequence

Series = list[float | None]


def _validate_period(period: int) -> None:
    if period < 1:
        raise ValueError("period must be a positive integer")


def _validate_values(values: Sequence[float]) -> None:
    if any(not math.isfinite(value) for value in values):
        raise ValueError("input values must all be finite numbers")


def sma(values: Sequence[float], period: int) -> Series:
    """Simple moving average; leading values are None until a full window exists."""
    _validate_period(period)
    _validate_values(values)
    output: Series = [None] * len(values)
    if len(values) < period:
        return output
    rolling_sum = sum(values[:period])
    output[period - 1] = rolling_sum / period
    for index in range(period, len(values)):
        rolling_sum += values[index] - values[index - period]
        output[index] = rolling_sum / period
    return output


def ema(values: Sequence[float], period: int) -> Series:
    """Exponential moving average seeded by the first full-period SMA."""
    _validate_period(period)
    _validate_values(values)
    output: Series = [None] * len(values)
    if len(values) < period:
        return output
    output[period - 1] = sum(values[:period]) / period
    multiplier = 2.0 / (period + 1)
    for index in range(period, len(values)):
        previous = output[index - 1]
        assert previous is not None
        output[index] = (values[index] - previous) * multiplier + previous
    return output


def rsi(values: Sequence[float], period: int = 14) -> Series:
    """Wilder RSI, aligned to input; flat windows are defined as RSI 50."""
    _validate_period(period)
    _validate_values(values)
    output: Series = [None] * len(values)
    if len(values) <= period:
        return output
    changes = [values[index] - values[index - 1] for index in range(1, len(values))]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    average_gain = sum(gains[:period]) / period
    average_loss = sum(losses[:period]) / period

    def value(gain: float, loss: float) -> float:
        if loss == 0:
            return 100.0 if gain > 0 else 50.0
        relative_strength = gain / loss
        return 100.0 - (100.0 / (1.0 + relative_strength))

    output[period] = value(average_gain, average_loss)
    for index in range(period + 1, len(values)):
        change_index = index - 1
        average_gain = (average_gain * (period - 1) + gains[change_index]) / period
        average_loss = (average_loss * (period - 1) + losses[change_index]) / period
        output[index] = value(average_gain, average_loss)
    return output


def macd(
    values: Sequence[float], fast_period: int = 12, slow_period: int = 26, signal_period: int = 9
) -> tuple[Series, Series, Series]:
    """Return aligned MACD line, signal line, and histogram (12, 26, 9 by default)."""
    for period in (fast_period, slow_period, signal_period):
        _validate_period(period)
    if fast_period >= slow_period:
        raise ValueError("fast_period must be less than slow_period")
    fast = ema(values, fast_period)
    slow = ema(values, slow_period)
    line: Series = [None] * len(values)
    for index, (fast_value, slow_value) in enumerate(zip(fast, slow, strict=True)):
        if fast_value is not None and slow_value is not None:
            line[index] = fast_value - slow_value

    line_start = slow_period - 1
    signal_values = ema([value for value in line[line_start:] if value is not None], signal_period)
    signal: Series = [None] * len(values)
    for offset, value in enumerate(signal_values):
        signal[line_start + offset] = value
    histogram = [
        line_value - signal_value if line_value is not None and signal_value is not None else None
        for line_value, signal_value in zip(line, signal, strict=True)
    ]
    return line, signal, histogram


def true_range(highs: Sequence[float], lows: Sequence[float], closes: Sequence[float]) -> Series:
    """True range; the first observation uses high minus low."""
    _validate_aligned(highs, lows, closes)
    output: Series = []
    for index, (high, low) in enumerate(zip(highs, lows, strict=True)):
        previous_close = closes[index - 1] if index > 0 else None
        candidates = [high - low]
        if previous_close is not None:
            candidates.extend((abs(high - previous_close), abs(low - previous_close)))
        output.append(max(candidates))
    return output


def atr(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], period: int = 14
) -> Series:
    """Wilder average true range, seeded with the first period's mean true range."""
    _validate_period(period)
    ranges = true_range(highs, lows, closes)
    output: Series = [None] * len(ranges)
    if len(ranges) < period:
        return output
    current = sum(value for value in ranges[:period] if value is not None) / period
    output[period - 1] = current
    for index in range(period, len(ranges)):
        current = (current * (period - 1) + ranges[index]) / period  # type: ignore[operator]
        output[index] = current
    return output


def bollinger_bands(
    values: Sequence[float], period: int = 20, deviations: float = 2.0
) -> tuple[Series, Series, Series]:
    """Return lower, middle, and upper bands using population standard deviation."""
    _validate_period(period)
    _validate_values(values)
    if deviations < 0 or not math.isfinite(deviations):
        raise ValueError("deviations must be a finite non-negative number")
    middle = sma(values, period)
    lower: Series = [None] * len(values)
    upper: Series = [None] * len(values)
    for index in range(period - 1, len(values)):
        mean = middle[index]
        assert mean is not None
        window = values[index - period + 1 : index + 1]
        variance = sum((value - mean) ** 2 for value in window) / period
        width = deviations * math.sqrt(variance)
        lower[index] = mean - width
        upper[index] = mean + width
    return lower, middle, upper


def volume_analysis(volumes: Sequence[float], period: int = 20) -> tuple[Series, Series]:
    """Return volume average and volume divided by its average for each window."""
    _validate_values(volumes)
    if any(volume < 0 for volume in volumes):
        raise ValueError("volume values cannot be negative")
    average = sma(volumes, period)
    ratio: Series = [
        volume / mean if mean is not None and mean != 0 else None
        for volume, mean in zip(volumes, average, strict=True)
    ]
    return average, ratio


def relative_volume(volumes: Sequence[float], period: int = 20) -> Series:
    """Compare each volume with the preceding period, excluding the current candle."""
    _validate_period(period)
    _validate_values(volumes)
    if any(volume < 0 for volume in volumes):
        raise ValueError("volume values cannot be negative")
    output: Series = [None] * len(volumes)
    for index in range(period, len(volumes)):
        average = sum(volumes[index - period : index]) / period
        if average > 0:
            output[index] = volumes[index] / average
    return output


def rate_of_change(values: Sequence[float], period: int = 12) -> Series:
    """Return percentage rate of change versus the close `period` observations earlier."""
    _validate_period(period)
    _validate_values(values)
    output: Series = [None] * len(values)
    for index in range(period, len(values)):
        previous = values[index - period]
        if previous == 0:
            continue
        output[index] = (values[index] / previous - 1.0) * 100.0
    return output


def periodic_returns(values: Sequence[float], periods: Sequence[int]) -> dict[int, float | None]:
    """Calculate latest percentage returns for the requested observation lags."""
    _validate_values(values)
    if not values:
        return dict.fromkeys(periods)
    result: dict[int, float | None] = {}
    for period in periods:
        _validate_period(period)
        previous_index = len(values) - 1 - period
        previous = values[previous_index] if previous_index >= 0 else None
        result[period] = (
            (values[-1] / previous - 1.0) * 100.0
            if previous is not None and previous != 0
            else None
        )
    return result


def historical_volatility(values: Sequence[float], period: int = 20) -> Series:
    """Annualized sample standard deviation of close-to-close returns (252 sessions)."""
    _validate_period(period)
    _validate_values(values)
    returns: list[float] = []
    for index in range(1, len(values)):
        previous = values[index - 1]
        returns.append(values[index] / previous - 1.0 if previous != 0 else 0.0)
    result: Series = [None] * len(values)
    if len(returns) < period:
        return result
    annualizer = math.sqrt(252.0) * 100.0
    for end in range(period, len(returns) + 1):
        window = returns[end - period : end]
        mean = sum(window) / period
        variance = (
            sum((value - mean) ** 2 for value in window) / (period - 1) if period > 1 else 0.0
        )
        result[end] = math.sqrt(variance) * annualizer
    return result


def max_drawdown(values: Sequence[float]) -> float | None:
    """Return the largest peak-to-trough drawdown over the supplied price series."""
    _validate_values(values)
    if not values:
        return None
    peak = values[0]
    worst = 0.0
    for value in values:
        peak = max(peak, value)
        if peak > 0:
            worst = min(worst, (value / peak - 1.0) * 100.0)
    return worst


def _validate_aligned(*series: Sequence[float]) -> None:
    lengths = {len(values) for values in series}
    if len(lengths) > 1:
        raise ValueError("high, low, and close series must have equal lengths")
    for values in series:
        _validate_values(values)
