#include "sensors.h"

#include <Arduino.h>

#include "config.h"

#if !USE_SIMULATED_SENSORS
#include <DallasTemperature.h>
#include <OneWire.h>
#endif

namespace duckie {

static RawVolts g_raw = {NAN, NAN};

#if USE_SIMULATED_SENSORS

// Realistic-looking water that drifts slowly, so the whole pipeline can be tested on a bare ESP32.
static float s_temp = 19.0f, s_turb = 1.6f, s_ph = 7.3f, s_batt = 4.15f;

static float jitter(float scale) { return scale * ((float)random(-1000, 1001) / 1000.0f); }

void sensorsBegin() { randomSeed(esp_random()); }

Reading readSensors() {
  s_temp = clampf(s_temp + jitter(0.05f), 0.0f, 35.0f);
  s_turb = clampf(s_turb + jitter(0.1f) - 0.02f * (s_turb - 1.5f), 0.1f, 50.0f);
  s_ph = clampf(s_ph + jitter(0.01f) - 0.01f * (s_ph - 7.3f), 0.0f, 14.0f);
  s_batt = clampf(s_batt - 0.0005f, 3.3f, 4.2f);
  g_raw = {NAN, NAN};
  return Reading{s_temp, s_turb, s_ph, s_batt, 0};
}

#else

static OneWire oneWire(PIN_ONEWIRE);
static DallasTemperature tempProbe(&oneWire);

// Volts at the pin, as the median of ADC_SAMPLES calibrated readings.
static float pinVolts(int pin) {
  float v[ADC_SAMPLES];
  for (int i = 0; i < ADC_SAMPLES; i++) {
    v[i] = analogReadMilliVolts(pin) / 1000.0f;  // uses the chip's factory ADC calibration
    delay(2);
  }
  return median(v, ADC_SAMPLES);
}

void sensorsBegin() {
  analogReadResolution(12);
  analogSetPinAttenuation(PIN_TURBIDITY, ADC_11db);  // full 0-3.3 V range
  analogSetPinAttenuation(PIN_PH, ADC_11db);
  analogSetPinAttenuation(PIN_BATTERY, ADC_11db);
  tempProbe.begin();
}

Reading readSensors() {
  tempProbe.requestTemperatures();
  float t = tempProbe.getTempCByIndex(0);
  // -127 = probe not found; 85.0 = the DS18B20's power-on value before a real conversion.
  if (t == DEVICE_DISCONNECTED_C || t == 85.0f || t < -5.0f || t > 60.0f) t = NAN;

  const float turbV = pinVolts(PIN_TURBIDITY) * TURBIDITY_DIVIDER;
  const float phV = pinVolts(PIN_PH) * PH_DIVIDER;
  const float battV = pinVolts(PIN_BATTERY) * BATTERY_DIVIDER;
  g_raw = {turbV, phV};
  return Reading{t, turbidityNtu(turbV), phFromVolts(phV, PH_CAL_V7, PH_CAL_V4), battV, 0};
}

#endif

RawVolts lastRawVolts() { return g_raw; }

}  // namespace duckie
