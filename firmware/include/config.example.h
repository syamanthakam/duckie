#pragma once
// Duckie firmware settings.
// Copy this file to config.h (same folder) and fill in your values. config.h is ignored by git,
// so your WiFi password and API key never get committed.

// ---- Network ---------------------------------------------------------------
#define WIFI_SSID "YOUR_WIFI_SSID"
#define WIFI_PASS "YOUR_WIFI_PASSWORD"
// Where the FastAPI backend runs, no trailing slash. Use http:// on your own network; https:// also needs the
// server's root certificate passed to HTTPClient::begin() in src/telemetry.cpp.
#define BACKEND_BASE_URL "http://192.168.1.50:8000"
#define DEVICE_ID "duckie-esp32-001"
#define API_KEY ""  // must match DUCKIE_API_KEY on the backend; leave empty if it isn't set

// ---- Sampling --------------------------------------------------------------
#define SAMPLE_INTERVAL_MS 30000UL  // one reading every 30 s
#define UPLOAD_EVERY_N_SAMPLES 1    // send readings in batches of N (raise it to save power)
#define USE_SIMULATED_SENSORS 1     // 1 = fake but realistic readings, no hardware needed; 0 = real sensors

// ---- Wiring ----------------------------------------------------------------
// Analog inputs must be ADC1 pins (GPIO 32-39): ADC2 can't be read while WiFi is on.
#define PIN_ONEWIRE 4     // DS18B20 waterproof temperature probe (4.7k pull-up to 3.3 V)
#define PIN_TURBIDITY 34  // analog turbidity sensor (e.g. DFRobot SEN0189) through a divider
#define PIN_PH 35         // analog pH board (e.g. DFRobot SEN0161) through a divider if it outputs > 3.3 V
#define PIN_BATTERY 33    // battery voltage through a 100k/100k divider

// ---- Calibration -----------------------------------------------------------
#define ADC_SAMPLES 31  // readings per measurement; the median is used to ignore spikes
// Multiply the voltage at the pin by these to get the sensor's real output voltage.
#define TURBIDITY_DIVIDER 1.5f  // 10k/20k divider: 4.5 V sensor output -> 3.0 V at the pin
#define PH_DIVIDER 1.0f
#define BATTERY_DIVIDER 2.0f
// Two-point pH calibration: dip the probe in pH 7 and pH 4 buffer solutions and note the
// voltages printed on the serial monitor (they are logged with every reading).
#define PH_CAL_V7 2.50f
#define PH_CAL_V4 3.03f
