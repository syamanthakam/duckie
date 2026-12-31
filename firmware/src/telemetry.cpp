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
  o["source"] = USE_SIMULATED_SENSORS ? "simulated" : "sensor";
  if (!isnan(r.temperature)) o["temperature"] = serialized(String(r.temperature, 2));
  if (!isnan(r.turbidity)) o["turbidity"] = serialized(String(r.turbidity, 2));
  if (!isnan(r.ph)) o["ph"] = serialized(String(r.ph, 2));
  if (!isnan(r.battery)) o["battery_v"] = serialized(String(r.battery, 3));
  if (r.epoch) {
    char ts[25];
    isoTime(r.epoch, ts, sizeof ts);
    o["timestamp"] = ts;
  }
}

int uploadBatch(Buffer& buffer) {
  if (buffer.empty()) return 0;

  const int n = buffer.size() < kMaxBatch ? buffer.size() : kMaxBatch;
  JsonDocument doc;
  JsonArray arr = doc["measurements"].to<JsonArray>();
  for (int i = 0; i < n; i++) {
    // A failed sensor is left out and the others are still sent. If all failed there is nothing to send.
    if (hasAnyValue(buffer.at(i))) addReading(arr, buffer.at(i));
  }
  if (arr.size() == 0) {
    Serial.printf("Skipping %d reading(s): no sensor is responding\n", n);
    buffer.popFront(n);
    return n;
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
    buffer.popFront(n);
    JsonDocument reply;
    const int rejected = deserializeJson(reply, http.getString()) ? 0 : (int)reply["rejected"].size();
    Serial.printf("Uploaded %d reading(s), %d still buffered\n", (int)arr.size() - rejected, buffer.size());
    if (rejected) {
      Serial.printf("Backend rejected %d: %s\n", rejected, reply["rejected"][0]["error"] | "unknown reason");
    }
  } else if (code == 400 || code == 422) {
    // The backend couldn't read the request at all (single bad values are reported in a 201 instead). Retrying
    // would block the buffer forever, so log it and move on. Auth or server errors are kept and retried.
    Serial.printf("Backend refused %d reading(s), dropping them: %s\n", (int)arr.size(), http.getString().c_str());
    buffer.popFront(n);
  } else {
    Serial.printf("Upload failed (HTTP %d), will retry: %s\n", code, http.getString().c_str());
  }
  http.end();
  return code == 201 ? n : -1;
}

}  // namespace duckie
