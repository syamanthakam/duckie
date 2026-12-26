#pragma once
#include "calibration.h"

namespace duckie {

constexpr int kBufferSize = 120;  // readings kept while offline (1 hour at one every 30 s)
constexpr int kMaxBatch = 50;     // readings per upload request
using Buffer = ReadingBuffer<kBufferSize>;

// Keeps WiFi connected without blocking the sampling loop; retries with growing back-off.
void wifiBegin();
bool wifiReady();

// Sends up to kMaxBatch buffered readings to POST /api/measurements/batch.
// Readings are removed from the buffer only after the backend confirms them.
// Returns the number sent, or -1 on failure.
int uploadBatch(Buffer& buffer);

}  // namespace duckie
