# Duckie firmware (ESP32)

## What it does

Every `SAMPLE_INTERVAL_MS` (30 s by default) the boat:

1. reads the sensors, taking the **median of 31 ADC samples** per analog channel to ignore spikes;
2. converts voltages to turbidity (NTU) and pH with the calibration in `include/config.h`;
3. stamps the reading with **UTC time from NTP** (so readings taken offline keep their real time);
4. adds it to a **buffer of 1440 readings** (12 hours at the default rate) that survives WiFi drop-outs, but not a restart;
5. uploads the buffer in batches of up to 50 to `POST /api/measurements/batch`, removing readings only after the
   backend confirms them. A batch sent twice is stored once.

Each reading says whether it is `simulated` or from a real `sensor`. If one sensor fails, its value is left out and the
others are still sent. If the boat starts without WiFi, readings wait up to two minutes for the clock; the time of
earlier readings is filled in once it syncs.

If WiFi is down it reconnects in the background with growing back-off (2 s up to 5 min) without pausing sampling.
If the buffer fills up, the oldest readings are dropped first and the count is printed on the serial monitor.

## Setup

```bash
cp include/config.example.h include/config.h
```

Edit `include/config.h`: WiFi name and password, the backend URL (for example `http://192.168.1.50:8000`),
the device ID, and the API key if the backend sets `DUCKIE_API_KEY`.

With `USE_SIMULATED_SENSORS 1` (the default) the firmware produces realistic drifting readings, so you can test the
whole pipeline with a bare ESP32 board. Set it to `0` once the sensors are wired.

```bash
pio run -t upload        # build and flash
pio device monitor       # watch readings and uploads at 115200 baud
```

## Wiring

| Sensor | ESP32 pin | Notes |
|---|---|---|
| DS18B20 waterproof temperature probe | GPIO 4 | 4.7 kΩ pull-up from data to 3.3 V |
| Analog turbidity sensor (e.g. DFRobot SEN0189) | GPIO 34 | Outputs up to ~4.5 V: use a 10 k / 20 k divider, `TURBIDITY_DIVIDER 1.5` |
| Analog pH board (e.g. DFRobot SEN0161) | GPIO 35 | Add a divider if it can exceed 3.3 V and set `PH_DIVIDER` |
| Battery voltage | GPIO 33 | 100 k / 100 k divider, `BATTERY_DIVIDER 2.0` |

Use ADC1 pins (GPIO 32–39) for analog inputs: ADC2 can't be read while WiFi is active.

## Calibration

- **pH (two-point):** put the probe in pH 7 buffer, note the `raw ... pH=` voltage on the serial monitor and set
  `PH_CAL_V7`; repeat in pH 4 buffer for `PH_CAL_V4`. Recalibrate every few weeks; probes drift.
- **Turbidity:** the firmware uses the voltage-to-NTU curve published for the SEN0189 (valid from 2.5 V to 4.2 V).
  For accurate numbers, compare against a known sample and adjust `TURBIDITY_DIVIDER`.
- **Temperature:** the DS18B20 is factory-calibrated; readings of −127 °C (probe missing) or 85 °C (power-on value)
  are discarded.

## Tests

The conversion maths and the offline buffer live in `include/calibration.h` with no Arduino dependencies, so they're
unit-tested on a PC:

```bash
pio test -e native
```
