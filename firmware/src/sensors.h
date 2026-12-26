#pragma once
#include "calibration.h"

namespace duckie {

// Starts the sensors (or the simulator when USE_SIMULATED_SENSORS is 1).
void sensorsBegin();

// Takes one full measurement. epoch is filled in by the caller.
Reading readSensors();

// Raw voltages from the last reading, printed on the serial monitor to help with calibration.
struct RawVolts {
  float turbidity;
  float ph;
};
RawVolts lastRawVolts();

}  // namespace duckie
