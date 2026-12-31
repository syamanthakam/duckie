#pragma once
// Pure functions that turn raw sensor voltages into water-quality values.
// No Arduino dependencies, so they are unit-tested on a normal PC (pio test -e native).
#include <math.h>
#include <stdint.h>

namespace duckie {

inline float clampf(float v, float lo, float hi) { return v < lo ? lo : (v > hi ? hi : v); }

// Turbidity in NTU from the sensor's output voltage (0-4.5 V scale), using the curve published
// for the DFRobot SEN0189 sensor. It is valid between 2.5 V (very murky) and 4.2 V (clear water).
// Calibrate against a known sample if you need lab-grade numbers.
inline float turbidityNtu(float sensorVolts) {
  const float v = clampf(sensorVolts, 2.5f, 4.2f);
  const float ntu = -1120.4f * v * v + 5742.3f * v - 4352.9f;
  return ntu < 0.0f ? 0.0f : ntu;
}

// pH from the probe voltage with a two-point calibration (voltage in pH 7 and pH 4 buffers).
// Returns NAN if the calibration points are too close to tell apart.
inline float phFromVolts(float volts, float v7, float v4) {
  const float span = v7 - v4;
  if (fabsf(span) < 0.01f) return NAN;
  const float ph = 7.0f + (volts - v7) * (3.0f / span);
  return clampf(ph, 0.0f, 14.0f);
}

// Median of n values (sorts the array in place). Robust to the occasional ADC spike.
inline float median(float* x, int n) {
  if (n <= 0) return NAN;
  for (int i = 1; i < n; i++) {
    const float key = x[i];
    int j = i - 1;
    while (j >= 0 && x[j] > key) {
      x[j + 1] = x[j];
      j--;
    }
    x[j + 1] = key;
  }
  return (n % 2) ? x[n / 2] : 0.5f * (x[n / 2 - 1] + x[n / 2]);
}

// One stored reading. epoch is seconds since 1970 (UTC), or 0 when the clock isn't synced yet.
struct Reading {
  float temperature;
  float turbidity;
  float ph;
  float battery;
  uint32_t epoch;
  uint32_t takenMs;  // millis() when it was taken, used to work out epoch once the clock syncs
};

// A reading can be sent if at least one of its sensors worked.
inline bool hasAnyValue(const Reading& r) { return !isnan(r.temperature) || !isnan(r.turbidity) || !isnan(r.ph); }

// Fixed-size FIFO that keeps readings while WiFi or the backend is down.
// When full, the oldest reading is dropped so the newest data always survives.
template <int N>
class ReadingBuffer {
 public:
  void push(const Reading& r) {
    if (count_ == N) {
      head_ = (head_ + 1) % N;
      count_--;
      dropped_++;
    }
    items_[(head_ + count_) % N] = r;
    count_++;
  }
  const Reading& at(int i) const { return items_[(head_ + i) % N]; }
  Reading& at(int i) { return items_[(head_ + i) % N]; }
  void popFront(int n) {
    if (n > count_) n = count_;
    head_ = (head_ + n) % N;
    count_ -= n;
  }
  int size() const { return count_; }
  bool empty() const { return count_ == 0; }
  uint32_t dropped() const { return dropped_; }

 private:
  Reading items_[N];
  int head_ = 0;
  int count_ = 0;
  uint32_t dropped_ = 0;
};

// Readings taken before the clock synced (e.g. switched on far from WiFi) have no time yet. Once the time is known,
// work out when each was taken from how long ago that was. Unsigned maths keeps this right when millis() wraps.
template <int N>
int fillMissingTimes(ReadingBuffer<N>& buffer, uint32_t nowEpoch, uint32_t nowMs) {
  int filled = 0;
  for (int i = 0; i < buffer.size(); i++) {
    Reading& r = buffer.at(i);
    if (r.epoch != 0) continue;
    r.epoch = nowEpoch - (nowMs - r.takenMs) / 1000;
    filled++;
  }
  return filled;
}

}  // namespace duckie
