// Duckie firmware: samples water-quality sensors on a fixed interval, keeps readings in a buffer
// while offline, and uploads them in batches to the FastAPI backend with the time they were taken.
#include <Arduino.h>
#include <time.h>

#include "config.h"
#include "sensors.h"
#include "telemetry.h"

using namespace duckie;

static Buffer g_buffer;
static unsigned long g_lastSample = 0;
static unsigned long g_nextUpload = 0;  // after a failed upload, wait before trying again
static bool g_firstSample = true;
static bool g_clockSynced = false;
static const unsigned long kClockWaitMs = 120000;  // send without times if NTP hasn't answered by then

static uint32_t utcNow() {
  const time_t now = time(nullptr);
  return now > 1700000000 ? (uint32_t)now : 0;  // 0 until NTP has synced
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.printf("\nDuckie firmware starting (device %s, %s sensors)\n", DEVICE_ID,
                USE_SIMULATED_SENSORS ? "simulated" : "real");
  sensorsBegin();
  wifiBegin();
}

void loop() {
  const unsigned long now = millis();
  if (g_firstSample || now - g_lastSample >= SAMPLE_INTERVAL_MS) {
    g_firstSample = false;
    g_lastSample = now;
    Reading r = readSensors();
    r.epoch = utcNow();
    r.takenMs = now;
    g_buffer.push(r);
    const RawVolts raw = lastRawVolts();
    Serial.printf("T=%.2fC turbidity=%.1fNTU pH=%.2f battery=%.2fV | raw turbidity=%.3fV pH=%.3fV | buffered=%d dropped=%lu\n",
                  r.temperature, r.turbidity, r.ph, r.battery, raw.turbidity, raw.ph, g_buffer.size(),
                  (unsigned long)g_buffer.dropped());
  }

  if (!g_clockSynced && utcNow() != 0) {
    g_clockSynced = true;
    const int filled = fillMissingTimes(g_buffer, utcNow(), millis());
    Serial.printf("Clock synced; worked out the time of %d earlier reading(s)\n", filled);
  }

  const bool timesReady = g_clockSynced || now >= kClockWaitMs;
  if (timesReady && g_buffer.size() >= UPLOAD_EVERY_N_SAMPLES && (long)(now - g_nextUpload) >= 0 && wifiReady()) {
    // Drain the backlog a batch at a time; on a failure, wait 15 s before trying again.
    int sent = 0;
    while (!g_buffer.empty() && (sent = uploadBatch(g_buffer)) > 0) {
    }
    if (sent < 0) g_nextUpload = millis() + 15000;
  }
  delay(50);
}
