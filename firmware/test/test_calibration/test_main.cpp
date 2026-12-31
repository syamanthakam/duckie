// Unit tests for the sensor maths in include/calibration.h. Run on a PC:  pio test -e native
#include <unity.h>

#include "calibration.h"

using namespace duckie;

void setUp() {}
void tearDown() {}

void test_turbidity_clear_water_is_near_zero() { TEST_ASSERT_FLOAT_WITHIN(1.0f, 0.9f, turbidityNtu(4.2f)); }

void test_turbidity_clamps_outside_valid_range() {
  TEST_ASSERT_EQUAL_FLOAT(turbidityNtu(4.2f), turbidityNtu(4.9f));  // above range = clear
  TEST_ASSERT_EQUAL_FLOAT(turbidityNtu(2.5f), turbidityNtu(1.0f));  // below range = max murk
  TEST_ASSERT_TRUE(turbidityNtu(2.5f) > 2900.0f);
}

void test_turbidity_rises_as_voltage_falls() { TEST_ASSERT_TRUE(turbidityNtu(3.5f) > turbidityNtu(4.0f)); }

void test_ph_hits_both_calibration_points() {
  TEST_ASSERT_FLOAT_WITHIN(0.001f, 7.0f, phFromVolts(2.50f, 2.50f, 3.03f));
  TEST_ASSERT_FLOAT_WITHIN(0.001f, 4.0f, phFromVolts(3.03f, 2.50f, 3.03f));
  TEST_ASSERT_FLOAT_WITHIN(0.01f, 10.0f, phFromVolts(1.97f, 2.50f, 3.03f));  // extrapolates to alkaline
}

void test_ph_is_clamped_and_rejects_bad_calibration() {
  TEST_ASSERT_EQUAL_FLOAT(14.0f, phFromVolts(-5.0f, 2.50f, 3.03f));
  TEST_ASSERT_EQUAL_FLOAT(0.0f, phFromVolts(9.0f, 2.50f, 3.03f));
  TEST_ASSERT_TRUE(isnan(phFromVolts(2.5f, 2.5f, 2.505f)));
}

void test_median_ignores_spikes() {
  float odd[] = {1.0f, 9.0f, 1.2f, 1.1f, 0.0f};
  TEST_ASSERT_EQUAL_FLOAT(1.1f, median(odd, 5));
  float even[] = {4.0f, 1.0f, 3.0f, 2.0f};
  TEST_ASSERT_EQUAL_FLOAT(2.5f, median(even, 4));
}

void test_buffer_keeps_order_and_drops_oldest_when_full() {
  ReadingBuffer<3> b;
  for (int i = 1; i <= 5; i++) b.push(Reading{(float)i, 0, 7, 4, (uint32_t)i});
  TEST_ASSERT_EQUAL_INT(3, b.size());
  TEST_ASSERT_EQUAL_UINT32(2, b.dropped());
  TEST_ASSERT_EQUAL_FLOAT(3.0f, b.at(0).temperature);
  TEST_ASSERT_EQUAL_FLOAT(5.0f, b.at(2).temperature);
  b.popFront(2);
  TEST_ASSERT_EQUAL_FLOAT(5.0f, b.at(0).temperature);
  b.popFront(10);
  TEST_ASSERT_TRUE(b.empty());
  b.push(Reading{6, 0, 7, 4, 6});
  TEST_ASSERT_EQUAL_FLOAT(6.0f, b.at(0).temperature);
}

void test_reading_is_sendable_if_any_sensor_works() {
  TEST_ASSERT_TRUE(hasAnyValue(Reading{NAN, NAN, 7.0f, 4, 0}));
  TEST_ASSERT_TRUE(hasAnyValue(Reading{20.0f, NAN, NAN, 4, 0}));
  TEST_ASSERT_FALSE(hasAnyValue(Reading{NAN, NAN, NAN, 4, 0}));  // a battery voltage alone isn't a reading
}

void test_missing_times_are_worked_out_after_clock_sync() {
  ReadingBuffer<3> b;
  b.push(Reading{1, 0, 7, 4, 0, 5000});
  b.push(Reading{2, 0, 7, 4, 1800000000u, 35000});  // already has a time: left alone
  b.push(Reading{3, 0, 7, 4, 0, 65000});
  TEST_ASSERT_EQUAL_INT(2, fillMissingTimes(b, 1800000100u, 65000));
  TEST_ASSERT_EQUAL_UINT32(1800000040u, b.at(0).epoch);
  TEST_ASSERT_EQUAL_UINT32(1800000000u, b.at(1).epoch);
  TEST_ASSERT_EQUAL_UINT32(1800000100u, b.at(2).epoch);
}

void test_missing_times_survive_millis_wraparound() {
  ReadingBuffer<1> b;
  b.push(Reading{1, 0, 7, 4, 0, 0xFFFFFFFFu - 9999u});  // 10 s before the 49-day rollover
  fillMissingTimes(b, 1800000100u, 20000);              // 20 s after it
  TEST_ASSERT_EQUAL_UINT32(1800000070u, b.at(0).epoch);
}

int main() {
  UNITY_BEGIN();
  RUN_TEST(test_turbidity_clear_water_is_near_zero);
  RUN_TEST(test_turbidity_clamps_outside_valid_range);
  RUN_TEST(test_turbidity_rises_as_voltage_falls);
  RUN_TEST(test_ph_hits_both_calibration_points);
  RUN_TEST(test_ph_is_clamped_and_rejects_bad_calibration);
  RUN_TEST(test_median_ignores_spikes);
  RUN_TEST(test_buffer_keeps_order_and_drops_oldest_when_full);
  RUN_TEST(test_reading_is_sendable_if_any_sensor_works);
  RUN_TEST(test_missing_times_are_worked_out_after_clock_sync);
  RUN_TEST(test_missing_times_survive_millis_wraparound);
  return UNITY_END();
}
