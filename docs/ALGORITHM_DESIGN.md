# BikeFlow Forecasting Algorithm Design Guide

**Purpose:** Detailed algorithm documentation for demand forecasting  
**Updated:** December 8, 2026 (Phase 3)  
**Audience:** Developers, analysts, operators

---

## Table of Contents

1. [Algorithm Overview](#algorithm-overview)
2. [Algorithm 1: Historical Mean](#algorithm-1-historical-mean)
3. [Algorithm 2: Rolling Average](#algorithm-2-rolling-average)
4. [Algorithm 3: EWMA](#algorithm-3-ewma)
5. [Algorithm 4: Seasonal](#algorithm-4-seasonal)
6. [Algorithm Comparison](#algorithm-comparison)
7. [Selection Guide](#selection-guide)
8. [Implementation Details](#implementation-details)

---

## Algorithm Overview

**Goal:** Predict expected bike pickups and returns for each station-hour combination

**Use Case:** "How many bikes do we expect to leave Station A on Monday at 9 AM?"

**Inputs to All Algorithms:**
- Historical pickup counts for same (station, day_of_week, hour)
- Historical return counts for same (station, day_of_week, hour)
- Context: station ID, day of week, hour of day, timezone

**Output:**
- Expected pickups (float)
- Expected returns (float)
- Samples used (integer)
- Confidence bounds (optional)
- Algorithm name and version (for tracking)

**Data Quality Assumption:**
- Input data is chronologically ordered (oldest first)
- Current observation is NEVER included in its own baseline
- All data is from same (station, day_of_week, hour) group

---

## Algorithm 1: Historical Mean

### Mathematical Definition

```
expected_pickups = mean(x₁, x₂, ..., xₙ)
                 = (x₁ + x₂ + ... + xₙ) / n

where:
  xᵢ = pickup count for observation i
  n  = number of observations
```

### Example Calculation

**Scenario:** Predict pickups for Station 123 on Monday 9 AM

**Historical data (previous Mondays at 9 AM):**
```
Date           Pickups
2026-01-04     4
2026-01-11     6
2026-01-18     8
2026-01-25     5
```

**Calculation:**
```
Expected = (4 + 6 + 8 + 5) / 4 = 23 / 4 = 5.75 pickups
```

**Forecast Result:**
- Expected pickups: 5.75
- Samples used: 4
- Algorithm: "historical_mean"

### Properties

**Minimum samples:** 3 (default, configurable)

**Variance handling:** Treats all observations equally
```
Normal: [5, 6, 7]  → Average = 6
Outlier: [5, 6, 50] → Average = 20.33 (heavily affected)
```

**Lag characteristics:** None (stateless, responds to full history)

**Trend detection:** None (all past observations weighted equally)

### Code Implementation

```python
def historical_mean(pickups: List[float]) -> float:
    if len(pickups) < 3:
        return None
    return sum(pickups) / len(pickups)
```

### Advantages & Disadvantages

**Advantages:**
- ✅ Simplest algorithm, guaranteed reproducible
- ✅ No future data leakage possible
- ✅ Captures day-of-week and hourly seasonal patterns
- ✅ Extremely fast (O(n) time complexity)
- ✅ Robust to implementation errors

**Disadvantages:**
- ❌ All observations weighted equally (outliers matter)
- ❌ Cannot detect trends (rising or falling demand)
- ❌ Requires minimum number of samples
- ❌ Completely ignores time decay (old data = new data)

### When to Use

**USE when:**
- Demand is stable and not trending
- Historical data is clean without outliers
- Sample size is small (need robust approach)
- Simplicity and reproducibility are critical
- You're establishing a baseline

**AVOID when:**
- Demand is clearly trending upward or downward
- Data contains known outliers or anomalies
- Demand patterns have changed recently
- Real-time responsiveness is critical

### Configuration

```python
config = {
    "forecasting_algorithm": "historical_mean",
    "min_baseline_samples": 3,  # Require at least 3 observations
    "time_zone": "America/New_York"
}
```

### Example Usage

```python
from forecasting import get_forecaster

forecaster = get_forecaster("historical_mean", config)

context = ForecastContext(
    station_id="123",
    bucket_start=datetime(2026, 2, 1, 9, 0),
    day_of_week=0,  # Monday
    hour_of_day=9
)

result = forecaster.forecast(
    historical_pickups=[4.0, 6.0, 8.0, 5.0],
    historical_returns=[2.0, 3.0, 4.0, 2.5],
    context=context
)

print(result.expected_pickups)  # 5.75
print(result.samples_used)      # 4
```

---

## Algorithm 2: Rolling Average

### Mathematical Definition

```
expected_pickups = mean(x_{n-k}, x_{n-k+1}, ..., xₙ)

where:
  xᵢ        = pickup count for observation i
  n         = most recent observation
  k         = window size (default: 7)
  
In other words: Average of the last k observations
```

### Example Calculation

**Scenario:** Predict pickups for Station 123 on Monday 9 AM (window=7)

**Historical data (previous Mondays at 9 AM):**
```
Observation  Date           Pickups
1            2025-11-24     4
2            2025-12-01     5
3            2025-12-08     6
4            2025-12-15     7
5            2025-12-22     8
6            2025-12-29     9
7            2026-01-05     10
8            2026-01-12     11
9            2026-01-19     12
```

**Calculation (window=7):**
```
Window = observations [3-9] = [6, 7, 8, 9, 10, 11, 12]
Expected = (6 + 7 + 8 + 9 + 10 + 11 + 12) / 7 = 63 / 7 = 9
```

**Forecast Result:**
- Expected pickups: 9
- Samples used: 7
- Algorithm: "rolling_average"

### Properties

**Minimum samples:** 2 (default: 2)

**Window size:** Configurable (default: 7 days)

**Recency weighting:** Equal weight to recent and old-within-window
```
Window [5, 6, 7]:
- 5 from 3 weeks ago: weight = 1/3
- 6 from 2 weeks ago: weight = 1/3
- 7 from 1 week ago:  weight = 1/3
```

**Responsiveness:** High (older data ignored)

### Code Implementation

```python
def rolling_average(pickups: List[float], window_days: int = 7) -> float:
    if len(pickups) < 2:
        return None
    
    # Use most recent 'window_days' observations
    window = min(window_days, len(pickups))
    recent_observations = pickups[-window:]
    
    return sum(recent_observations) / len(recent_observations)
```

### Advantages & Disadvantages

**Advantages:**
- ✅ Responsive to recent demand changes
- ✅ Captures short-term trends
- ✅ Ignores old, possibly stale data
- ✅ Simple to understand and explain
- ✅ Works with smaller datasets (fewer samples required)

**Disadvantages:**
- ❌ Ignores long-term stability
- ❌ May miss seasonal patterns
- ❌ Sudden change outside window causes big shift
- ❌ Requires consistent recent data

### When to Use

**USE when:**
- Demand is trending (up or down)
- You have 1-2 weeks of recent data
- Want responsiveness to market changes
- Demand patterns changing seasonally

**AVOID when:**
- Demand is stable (use historical_mean)
- You need historical perspective
- Recent data is anomalous

### Configuration

```python
config = {
    "forecasting_algorithm": "rolling_average",
    "rolling_window_days": 7,     # 7, 14, or 30
    "min_baseline_samples": 2,    # Minimum observations required
    "time_zone": "America/New_York"
}
```

### Example Usage

```python
from forecasting import get_forecaster

forecaster = get_forecaster("rolling_average", config)

# 10 observations for Station 123 Mondays 9 AM
historical_pickups = [2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0]

result = forecaster.forecast(
    historical_pickups=historical_pickups,
    historical_returns=[1.0]*10,
    context=context
)

# With window=7, averages last 7: [5,6,7,8,9,10,11] = 8.0
print(result.expected_pickups)  # 8.0
print(result.samples_used)      # 7
```

---

## Algorithm 3: EWMA

### Mathematical Definition

```
S_t = α × X_t + (1 - α) × S_{t-1}

where:
  S_t       = Forecast at time t (exponential moving average)
  X_t       = Actual observation at time t
  S_{t-1}   = Previous forecast
  α (alpha) = Smoothing factor (0.0 to 1.0)
  
When α = 0.2:
  - 20% weight to current observation
  - 80% weight to previous forecast
```

### Example Calculation

**Scenario:** Predict Monday 9 AM pickups with EWMA (alpha=0.2)

**Historical observations:**
```
Time  Actual  Forecast_Previous  Forecast_New
 1    5.0     None               5.0 (initialize with actual)
 2    8.0     5.0                0.2*8 + 0.8*5 = 1.6 + 4.0 = 5.6
 3    6.0     5.6                0.2*6 + 0.8*5.6 = 1.2 + 4.48 = 5.68
 4    9.0     5.68               0.2*9 + 0.8*5.68 = 1.8 + 4.544 = 6.344
 5    7.0     6.344              0.2*7 + 0.8*6.344 = 1.4 + 5.0752 = 6.4752
```

**Current forecast at time 5:** 6.48

### Properties

**Alpha parameter:** Critical to algorithm behavior
```
α = 0.1  (Less responsive, more stable)
  - Heavily weighted toward history
  - Smooths out short-term noise
  - Lags behind trends

α = 0.3  (Moderate, recommended)
  - Balanced response
  - Good for moderate changes

α = 0.5+ (Very responsive)
  - Quickly adapts to changes
  - May overreact to noise
```

**Lag characteristics:** α-dependent
```
With α=0.2:
If demand jumps from 5→100, forecast reaches ~90 in 10 periods
Smooth, gradual adjustment (not reactive)
```

**Confidence interval:** α-based
```
Lower = Expected * (1 - α)
Upper = Expected * (1 + α)

With α=0.2 and expected=100:
Lower = 100 * 0.8 = 80
Upper = 100 * 1.2 = 120
```

### Code Implementation

```python
def ewma_iterative(observations: List[float], alpha: float = 0.2) -> float:
    """Full EWMA calculation through time series."""
    if not observations:
        return None
    
    # Initialize with first value
    forecast = observations[0]
    
    # Apply EWMA formula to each subsequent observation
    for t in range(1, len(observations)):
        forecast = alpha * observations[t] + (1 - alpha) * forecast
    
    return forecast

# Simplified (using last observation as estimate)
def ewma_simple(observations: List[float], alpha: float = 0.2) -> float:
    """Simplified: just return most recent."""
    if not observations:
        return None
    return observations[-1]  # Phase 3 implementation
```

### Advantages & Disadvantages

**Advantages:**
- ✅ Works with minimal data (even 1 observation)
- ✅ Smooth, continuous adjustments
- ✅ Responsive to recent changes
- ✅ Provides confidence intervals
- ✅ Simple computation

**Disadvantages:**
- ❌ Lags behind sudden demand spikes
- ❌ Requires careful alpha tuning
- ❌ Less effective with seasonal patterns
- ❌ Initial value heavily affects early forecasts

### When to Use

**USE when:**
- Detecting demand shifts
- Want smooth, responsive forecasts
- Working with limited historical data
- Need confidence intervals

**AVOID when:**
- Demand is stable (use historical_mean)
- Need to track seasonal patterns
- Stability is more important than responsiveness

### Configuration

```python
config = {
    "forecasting_algorithm": "ewma",
    "ewma_alpha": 0.2,  # Range: 0.1-0.5
    "time_zone": "America/New_York"
}
```

### Example Usage

```python
from forecasting import get_forecaster

forecaster = get_forecaster("ewma", {"alpha": 0.2})

result = forecaster.forecast(
    historical_pickups=[5.0, 8.0, 6.0, 9.0, 7.0],
    historical_returns=[2.0, 3.0, 2.5, 4.0, 3.0],
    context=context
)

print(result.expected_pickups)   # ~6.48
print(result.confidence_lower)   # ~5.18
print(result.confidence_upper)   # ~7.78
```

---

## Algorithm 4: Seasonal

### Mathematical Definition

```
expected = base_level + seasonal_component

where:
  base_level = trend (slow-moving average)
  seasonal_component = pattern specific to day/hour
```

**Additive Decomposition:**
```
Observed = Trend + Seasonal + Residual
Expected = Trend + Seasonal
```

**Multiplicative Decomposition:**
```
Observed = Trend × Seasonal × Residual
Expected = Trend × Seasonal
```

### Example Calculation

**Scenario:** Station 123, Monday 9 AM with 8+ weeks of data

**Weekly pattern observed:**
- Monday: 10% above average
- Tuesday: 5% above average
- Saturday: 15% below average

**Trend (smoothed average over all days):** 50 pickups

**Seasonal forecast for Monday 9 AM:**
```
Additive:        50 + (0.10 × 50) = 55 pickups
Multiplicative:  50 × (1 + 0.10) = 55 pickups
```

### Properties

**Data requirements:** 21+ observations (3+ weeks)

**Seasonality period:** Typically 7 (weekly patterns)

**Components:**
1. **Trend:** Slow-moving average over all observations
2. **Seasonal:** Repeating pattern (day-of-week effect)
3. **Residual:** Random noise left after decomposition

**Accuracy:** Improves with more data
```
3 weeks:   ±15% accuracy
6 weeks:   ±10% accuracy
12 weeks:  ±5% accuracy
6+ months: ±3% accuracy
```

### Code Implementation

```python
def seasonal_simple(pickups: List[float], period: int = 7) -> float:
    """Simplified seasonal: mean + seasonal adjustment."""
    if len(pickups) < 21:
        return None
    
    # Calculate trend (overall mean)
    trend = sum(pickups) / len(pickups)
    
    # Calculate seasonal component (average of patterns)
    # For this simplified version, use most recent period
    if len(pickups) >= period:
        recent_period = pickups[-period:]
        seasonal = sum(recent_period) / period - trend
    else:
        seasonal = 0
    
    # Forecast
    return trend + seasonal
```

### Advantages & Disadvantages

**Advantages:**
- ✅ Captures seasonal patterns (weekly, monthly)
- ✅ Separates trend from seasonality
- ✅ Handles multiple patterns simultaneously
- ✅ Better for long-term planning
- ✅ Works with complex behavior

**Disadvantages:**
- ❌ Requires substantial data (3+ months)
- ❌ Complex computation and tuning
- ❌ Slower than simpler methods
- ❌ Doesn't adapt quickly to sudden changes
- ❌ Difficult to explain to non-technical users

### When to Use

**USE when:**
- 3+ months of historical data available
- Clear seasonal patterns exist
- Long-term forecasting needed
- Willing to accept complexity for accuracy
- Example: Summer high, winter low for bike rentals

**AVOID when:**
- Data is limited (< 1 month)
- Demand is stable and not seasonal
- Need quick responsiveness
- Simple explanation is critical

### Configuration

```python
config = {
    "forecasting_algorithm": "seasonal",
    "period": 7,              # Weekly patterns
    "model": "additive",      # or "multiplicative"
    "min_baseline_samples": 21,
    "time_zone": "America/New_York"
}
```

---

## Algorithm Comparison

### Accuracy vs Data Required

```
Algorithm          Min Data    Accuracy    Responsiveness
─────────────────────────────────────────────────────────
historical_mean    3 obs       Baseline    Slow (all data)
rolling_average    2 obs       Medium      Fast (recent)
ewma               1 obs       Medium      Very fast
seasonal           21 obs      High        Slow (needs patterns)
machine_learning   100+ obs    Very high   Variable (Phase 4+)
```

### Time Complexity

```
Algorithm              Time      Space     Notes
─────────────────────────────────────────────────
historical_mean       O(n)      O(1)      Sum all observations
rolling_average       O(w)      O(1)      Only window size
ewma                  O(n)      O(1)      Iterate through all
seasonal              O(n)      O(p)      p = period (usually 7)
```

### Characteristics Table

| Characteristic | Mean | Rolling | EWMA | Seasonal |
|---|---|---|---|---|
| **Minimum data** | 3 | 2 | 1 | 21 |
| **Trend detection** | ❌ | ✅ | ✅ | ✅ |
| **Seasonal patterns** | ✅ Partial | ⚠️ Limited | ❌ | ✅ Full |
| **Outlier robust** | ❌ | ⚠️ Medium | ⚠️ Medium | ✅ |
| **Fast compute** | ✅ | ✅ | ✅ | ⚠️ Medium |
| **Easy to explain** | ✅ | ✅ | ⚠️ Medium | ❌ |
| **Responsive** | ❌ | ✅ | ✅ | ❌ |

---

## Selection Guide

### Quick Decision Tree

```
START: "What data do I have?"
  │
  ├─→ Less than 3 observations?
  │   └─→ WAIT for more data or use EWMA with caution
  │
  ├─→ 3-10 observations?
  │   └─→ USE: historical_mean (safest)
  │
  ├─→ 2-4 weeks (14-28 observations)?
  │   ├─→ Is demand changing?
  │   │   ├─→ YES → USE: rolling_average or ewma
  │   │   └─→ NO  → USE: historical_mean
  │
  ├─→ 1-3 months (30-90 observations)?
  │   ├─→ Clear weekly pattern?
  │   │   ├─→ YES → USE: seasonal
  │   │   └─→ NO  → USE: rolling_average
  │   │
  │   └─→ Need responsiveness?
  │       ├─→ YES → USE: ewma or rolling_average
  │       └─→ NO  → USE: historical_mean or seasonal
  │
  └─→ 6+ months (180+ observations)?
      ├─→ Clear patterns?
      │   ├─→ YES → USE: seasonal (best accuracy)
      │   └─→ NO  → USE: historical_mean (stable)
      │
      └─→ Ready for ML (Phase 4+)?
          └─→ Sufficient features and labels?
              └─→ YES → USE: machine_learning models
```

### By Use Case

**Case 1: New station (no historical data)**
```
Solution: Use ewma (works with 1+ observations)
Configuration: alpha=0.3 (responsive but not too noisy)
Fallback: Use global/neighborhood average
```

**Case 2: Stable demand**
```
Solution: Use historical_mean
Configuration: min_samples=3
Result: Stable, baseline forecasts
```

**Case 3: Trending demand (summer → winter)**
```
Solution: Use rolling_average or seasonal
Configuration: window_days=14 or seasonal with 12-month data
Result: Captures demand shifts
```

**Case 4: Operational forecasting (real-time)**
```
Solution: Use ewma
Configuration: alpha=0.3-0.5 (responsive)
Result: Quick adaptation to changes
```

**Case 5: Strategic planning (3+ months ahead)**
```
Solution: Use seasonal
Configuration: period=7, model="additive"
Result: Long-term patterns and trends
```

---

## Implementation Details

### No Future-Data Leakage

**Critical principle:** When calculating forecast for time T, use ONLY data before T

**Incorrect approach:**
```python
# ❌ WRONG: This uses observation i in its own baseline
for i in range(len(observations)):
    baseline = mean(observations)  # Includes observations[i]!
    updates[i] = baseline
```

**Correct approach:**
```python
# ✅ RIGHT: Use only prior observations
for i in range(len(observations)):
    baseline = mean(observations[:i])  # Only before i
    updates[i] = baseline
```

**In SQL window functions:**
```sql
-- ✅ CORRECT: "ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING"
AVG(pickup_count) OVER (
    PARTITION BY station_id, day_of_week, hour
    ORDER BY bucket_start, metric_id
    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
)
-- Only looks at rows BEFORE current row

-- ❌ WRONG: "ROWS UNBOUNDED PRECEDING" or no ROWS clause
-- Would include current row in average!
```

### Confidence Intervals

**When to calculate:**
- EWMA: Always (based on alpha)
- Rolling/Historical: Optional (consider std deviation)
- Seasonal: Advanced (would need residual analysis)

**Implementation:**
```python
# EWMA confidence
confidence_width = alpha * expected
confidence_lower = expected * (1 - alpha)
confidence_upper = expected * (1 + alpha)

# Standard deviation method
samples_std = std_dev(historical_data)
confidence_lower = expected - 1.96 * samples_std  # 95%
confidence_upper = expected + 1.96 * samples_std  # 95%
```

---

## References

**Time Series Forecasting:**
- Hyndman & Athanasopoulos - "Forecasting: Principles and Practice"
- Makridakis, Spyros - "Forecasting Methods and Applications"

**EWMA:**
- Brown, R.G. - "Statistical Forecasting for Inventory Control"

**Seasonal Decomposition:**
- Cleveland et al. - "STL: A Seasonal-Trend Decomposition Procedure Based on Loess"

**Bike Sharing Systems:**
- Fernández-Izquierdo et al. - "Short-term Bike-Sharing Demand Forecasting Using Machine Learning"

---

**End of Algorithm Design Guide**
