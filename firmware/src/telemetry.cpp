#include "telemetry.h"

#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <WiFi.h>
#include <time.h>

#include "config.h"

namespace duckie {

static unsigned long s_nextAttempt = 0;
static unsigned long s_backoff = 2000;  // ms, doubles up to 5 minutes

void wifiBegin() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  // UTC time from NTP so each reading carries the moment it was taken, even if uploaded later.
  configTime(0, 0, "pool.ntp.org", "time.nist.gov");
  s_nextAttempt = millis() + 15000;
}

bool wifiReady() {
  if (WiFi.status() == WL_CONNECTED) {
    s_backoff = 2000;
    return true;
  }
  const unsigned long now = millis();
  if ((long)(now - s_nextAttempt) >= 0) {
    Serial.printf("WiFi down, reconnecting (next try in %lu s)\n", s_backoff / 1000);
    WiFi.disconnect();
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    s_nextAttempt = now + s_backoff;
    s_backoff = s_backoff * 2 > 300000UL ? 300000UL : s_backoff * 2;
  }
  return false;
}

static void isoTime(uint32_t epoch, char* out, size_t len) {
  const time_t t = (time_t)epoch;
  struct tm tm;
  gmtime_r(&t, &tm);
  strftime(out, len, "%Y-%m-%dT%H:%M:%SZ", &tm);
}

static void addReading(JsonArray arr, const Reading& r) {
  JsonObject o = arr.add<JsonObject>();
  o["device_id"] = DEVICE_ID;
  o["temperature"] = serialized(String(r.temperature, 2));
  o["turbidity"] = serialized(String(r.turbidity, 2));
  o["ph"] = serialized(String(r.ph, 2));
  if (!isnan(r.battery)) o["battery_v"] = serialized(String(r.battery, 3));
  if (r.epoch) {
    char ts[25];
    isoTime(r.epoch, ts, sizeof ts);
    o["timestamp"] = ts;
  }
}

int uploadBatch(Buffer& buffer) {
  if (buffer.empty()) return 0;

  // Readings with a failed sensor (NaN) can't be sent as JSON numbers; drop them with a log line.
  while (!buffer.empty() && (isnan(buffer.at(0).temperature) || isnan(buffer.at(0).ph))) {
    Serial.println("Dropping a reading with a failed sensor (temperature or pH missing)");
    buffer.popFront(1);
  }
  const int n = buffer.size() < kMaxBatch ? buffer.size() : kMaxBatch;
  if (n == 0) return 0;

  JsonDocument doc;
  JsonArray arr = doc["measurements"].to<JsonArray>();
  int added = 0;
  for (int i = 0; i < n; i++) {
    const Reading& r = buffer.at(i);
    if (isnan(r.temperature) || isnan(r.ph)) break;  // sent in the next batch after cleanup
    addReading(arr, r);
    added++;
  }
  String body;
  serializeJson(doc, body);

  HTTPClient http;
  http.setTimeout(10000);
  http.begin(String(BACKEND_BASE_URL) + "/api/measurements/batch");
  http.addHeader("Content-Type", "application/json");
  if (strlen(API_KEY) > 0) http.addHeader("X-API-Key", API_KEY);
  const int code = http.POST(body);
  if (code == 201) {
    buffer.popFront(added);
    Serial.printf("Uploaded %d reading(s), %d still buffered\n", added, buffer.size());
  } else if (code == 400 || code == 422) {
    // The backend rejected the data itself (e.g. an impossible value). Retrying would block the
    // buffer forever, so log it and move on. Auth or server errors are kept and retried instead.
    Serial.printf("Backend rejected %d reading(s), dropping them: %s\n", added, http.getString().c_str());
    buffer.popFront(added);
  } else {
    Serial.printf("Upload failed (HTTP %d), will retry: %s\n", code, http.getString().c_str());
  }
  http.end();
  return code == 201 ? added : -1;
}

}  // namespace duckie
