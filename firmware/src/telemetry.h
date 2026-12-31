#pragma once
#include "calibration.h"

namespace duckie {

constexpr int kBufferSize = 1440;  // readings kept in RAM while offline (12 hours at one every 30 s)
constexpr int kMaxBatch = 50;     // readings per upload request
using Buffer = ReadingBuffer<kBufferSize>;

// Keeps WiFi connected without blocking the sampling loop; retries with growing back-off.
void wifiBegin();
bool wifiReady();

// Sends up to kMaxBatch buffered readings to POST /api/measurements/batch.
// Readings are removed from the buffer only after the backend confirms them. If the confirmation gets lost they are
// sent again, and the backend recognises them by device, time and values.
// Returns the number sent, or -1 on failure.
int uploadBatch(Buffer& buffer);

}  // namespace duckie
