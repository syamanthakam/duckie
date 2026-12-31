# From simulated readings to a real lake

**Status:** the software is built and tested with simulated readings. No sensors have been connected yet, and no real
water data has been collected. This guide is the plan for getting there. Fill in each results table as you go, and
don't move to the next stage until the current one passes.

The pass limits below are starting points, not standards. Tighten or loosen them to suit what you need to measure.

## Parts

| Part | Example | Needed for |
|---|---|---|
| ESP32 dev board | esp32dev / WROOM-32 | everything |
| Waterproof temperature probe + 4.7 kΩ resistor | DS18B20 | temperature |
| Turbidity sensor + 10 kΩ and 20 kΩ resistors | DFRobot SEN0189 | turbidity |
| pH probe and board | DFRobot SEN0161 | pH |
| pH 4 and pH 7 buffer solutions | any | calibrating pH |
| Separate thermometer and a pH meter or strips | any you trust | checking Duckie against something |
| Battery, waterproof box, cable glands | | stages 3 and 4 |

Check the datasheet for how long your pH probe may stay in water: many low-cost ones are for spot checks, not for
being left in. Keep the top of the SEN0189 turbidity sensor dry, because only its tip is waterproof.

## Stage 1: on the desk

Wire it as shown in [firmware/README.md](../firmware/README.md), set `USE_SIMULATED_SENSORS 0`, and flash.

Before connecting an analog sensor to the ESP32, measure its divided output with a multimeter. It must never go above
3.3 V.

| Check | Pass if | Result |
|---|---|---|
| Dashboard badge | says "sensor data", not "simulated data" | |
| Unplug the temperature probe | temperature shows "no data", the other two keep arriving | |
| Switch the backend off for 10 minutes, then on | no gap and no duplicates in the CSV | |
| Reset the router | readings resume by themselves | |

## Stage 2: in a bucket

Calibrate pH first (two-point, in the firmware README). Then take 10 readings of each and compare with your reference.

| Water | Reference temp | Duckie temp | Reference pH | Duckie pH | Duckie NTU |
|---|---|---|---|---|---|
| Cold tap water | | | | | |
| Warm tap water | | | | | |
| pH 4 buffer (pH probe only) | | | 4.0 | | |
| Tap water with a little soil | | | | | |

Pass if temperature is within 1 °C and pH within 0.3 of the reference, and turbidity goes up with the soil. Without a
turbidity standard, treat NTU as "clearer or murkier", not as an exact number.

## Stage 3: endurance

Run it on battery in the closed box, with the probes in a bucket, for 24 hours.

| Check | Pass if | Result |
|---|---|---|
| Readings received | at least 95% of the 2,880 expected | |
| Battery | voltage logged throughout; note how long it lasts | |
| Box | dry inside (put a paper towel in it) | |

Do a leak test with the box **empty** before the electronics go in.

## Stage 4: from the shore

Get permission from whoever manages the water. Keep the boat on a line, stay out of the water yourself, and pick a calm
day. Take a hand sample next to the boat at the start and the end, and compare it with what Duckie reports.

After this stage the project can honestly say it has collected real lake data. Export it and keep it with the date,
place and the reference samples:

```bash
curl -o lake-test.csv "http://localhost:8000/api/export.csv?source=sensor"
```

## Known limits

- The offline buffer is in memory, so a power cut or restart loses readings that haven't been uploaded.
- The firmware doesn't steer the boat. It has no motor control or GPS yet.
- Turbidity uses the sensor maker's published curve, not a calibration of your own sensor.
