// Earshot - the firmware's sound arithmetic (EarshotCore.h), run on a computer with made-up
// sound. Prints one JSON report. Build and run it with run_host_test.py.
#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

#include "../earshot/EarshotCore.h"

using earshot::Alert;
using earshot::Block;
using earshot::Exposure;
using earshot::Meter;

static const double PI = 3.14159265358979323846;
static const double FULL_SCALE = 8388608.0;  // 2^23

struct Check {
  std::string name;
  bool pass;
  double got;
  std::string wanted;
};

static std::vector<Check> checks;

static void expectNear(const std::string& name, double got, double wanted, double tolerance) {
  char text[96];
  snprintf(text, sizeof(text), "%.4g +/- %.3g", wanted, tolerance);
  checks.push_back({name, std::fabs(got - wanted) <= tolerance, got, text});
}

static void expectTrue(const std::string& name, bool value) {
  checks.push_back({name, value, value ? 1.0 : 0.0, "true"});
}

// IEC 61672-1, the A-weighting formula, in dB relative to 1 kHz.
static double standardA(double f) {
  const double f2 = f * f;
  const double ra = (12194.217 * 12194.217 * f2 * f2) /
                    ((f2 + 20.598997 * 20.598997) *
                     std::sqrt((f2 + 107.65265 * 107.65265) * (f2 + 737.86223 * 737.86223)) *
                     (f2 + 12194.217 * 12194.217));
  return 20.0 * std::log10(ra) + 2.0;
}

// The level the meter reports for a steady sine: 0.5 s to settle, then the mean of 1 s.
static double sineLevel(Meter& meter, double frequency, double amplitude, double offset, bool* clipped) {
  meter.reset();
  double sumPa2 = 0.0;
  int blocks = 0;
  bool anyClip = false;
  const uint32_t total = earshot::SAMPLE_RATE * 3 / 2;
  for (uint32_t n = 0; n < total; n++) {
    const double value = offset + amplitude * std::sin(2.0 * PI * frequency * n / earshot::SAMPLE_RATE);
    const int32_t sample = (int32_t)std::lround(value);
    if (meter.feed(sample) && n >= earshot::SAMPLE_RATE / 2) {
      sumPa2 += meter.block().pa2;
      blocks++;
      anyClip = anyClip || meter.block().clipped;
    }
  }
  if (clipped) *clipped = anyClip;
  return earshot::levelOf(sumPa2 / blocks);
}

int main() {
  Meter meter;

  // --- 1. the A-weighting curve against the standard's formula --------------------------------
  const double thirds[] = {20,   25,   31.5, 40,   50,   63,   80,   100,  125,   160,   200,
                           250,  315,  400,  500,  630,  800,  1000, 1250, 1600,  2000,  2500,
                           3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000};
  const double half = FULL_SCALE * 0.5;
  const double at1k = sineLevel(meter, 1000.0, half, 0.0, nullptr);
  double worstTo10k = 0.0;
  std::string curve = "[";
  for (double frequency : thirds) {
    const double got = sineLevel(meter, frequency, half, 0.0, nullptr) - at1k;
    const double wanted = standardA(frequency) - standardA(1000.0);
    const double difference = got - wanted;
    if (frequency <= 10000.0 && std::fabs(difference) > worstTo10k) worstTo10k = std::fabs(difference);
    char row[160];
    snprintf(row, sizeof(row), "%s{\"hz\": %g, \"standard\": %.2f, \"filter\": %.2f, \"difference\": %.2f}",
             curve.size() > 1 ? ", " : "", frequency, wanted, got, difference);
    curve += row;
  }
  curve += "]";
  expectNear("A-weighting: worst difference from the standard, 20 Hz to 10 kHz, in dB", worstTo10k, 0.0, 0.3);

  // --- 2. absolute level -----------------------------------------------------------------------
  bool clipped = false;
  const double at94 = sineLevel(meter, 1000.0, FULL_SCALE * std::pow(10.0, -26.0 / 20.0), 0.0, &clipped);
  expectNear("1 kHz at -26 dBFS reads 94 dB (the datasheet's sensitivity)", at94, 94.0, 0.05);
  expectTrue("94 dB is not flagged as over the ceiling", !clipped);

  const double atFull = sineLevel(meter, 1000.0, FULL_SCALE - 1.0, 0.0, &clipped);
  expectNear("a full-scale 1 kHz sine reads 120 dB", atFull, 120.0, 0.05);
  expectTrue("and is flagged as over the ceiling", clipped);

  const double quiet = sineLevel(meter, 1000.0, FULL_SCALE * std::pow(10.0, -80.0 / 20.0), 0.0, &clipped);
  expectNear("1 kHz at -80 dBFS reads 40 dB", quiet, 40.0, 0.1);

  const double withOffset = sineLevel(meter, 1000.0, half, FULL_SCALE * 0.1, nullptr);
  expectNear("a steady offset on the microphone changes nothing", withOffset, at1k, 0.02);

  meter.setCalibrationDb(2.0f);
  const double calibrated = sineLevel(meter, 1000.0, FULL_SCALE * std::pow(10.0, -26.0 / 20.0), 0.0, nullptr);
  expectNear("calibration of +2 dB reads 96 dB", calibrated, 96.0, 0.05);
  meter.setCalibrationDb(0.0f);

  meter.reset();
  bool finite = true;
  for (uint32_t n = 0; n < earshot::SAMPLE_RATE; n++) {
    if (meter.feed(0)) finite = finite && std::isfinite(meter.block().levelDb) && meter.block().pa2 == 0.0;
  }
  expectTrue("silence gives a number, not an error", finite);

  // --- 3. the dose -------------------------------------------------------------------------------
  // WHO-ITU H.870 mode 1: 80 dB for 40 h is 100 %. By equal energy 100 dB uses it in 24 minutes.
  Exposure exposure;
  Block loud;
  loud.pa2 = earshot::pa2Of(100.0f);
  loud.levelDb = 100.0f;
  loud.clipped = false;
  std::vector<int> alerts;
  std::vector<uint32_t> alertSeconds;
  uint32_t leftAtStart = 0;
  for (uint32_t second = 0; second < 24 * 60; second++) {
    for (int b = 0; b < earshot::BLOCKS_PER_SECOND; b++) exposure.add(loud);
    if (second == 0) leftAtStart = exposure.secondsLeft();
    const Alert alert = exposure.takeAlert();
    if (alert != earshot::ALERT_NONE) {
      alerts.push_back((int)alert);
      alertSeconds.push_back(second + 1);
    }
  }
  expectNear("24 minutes at 100 dB use 100 % of the week", exposure.dosePercent(), 100.0, 0.05);
  expectNear("after 1 s at 100 dB, 1439 s are left", leftAtStart, 1439.0, 1.0);
  // Exactly 100 dB sits on the venue limit, so that alert is left out here and tested below.
  std::vector<int> doseAlerts;
  std::vector<uint32_t> doseSeconds;
  for (size_t i = 0; i < alerts.size(); i++) {
    if (alerts[i] == earshot::ALERT_VENUE) continue;
    doseAlerts.push_back(alerts[i]);
    doseSeconds.push_back(alertSeconds[i]);
  }
  expectTrue("dose alerts in order: half, most, all",
             doseAlerts.size() == 3 && doseAlerts[0] == earshot::ALERT_HALF && doseAlerts[1] == earshot::ALERT_MOST &&
                 doseAlerts[2] == earshot::ALERT_ALL);
  expectNear("half is reached at 12 minutes", doseAlerts.empty() ? 0 : doseSeconds[0], 720.0, 1.0);
  expectNear("80 % is reached at 19.2 minutes", doseAlerts.size() < 2 ? 0 : doseSeconds[1], 1152.0, 1.0);
  expectNear("15-minute average reads 100 dB", exposure.venueDb(), 100.0, 0.01);
  expectNear("loudest second reads 100 dB", exposure.loudestDb(), 100.0, 0.01);
  expectTrue("100 dB is the earplug zone", exposure.zone() == earshot::ZONE_PLUG);
  for (int b = 0; b < earshot::BLOCKS_PER_SECOND; b++) exposure.add(loud);
  expectNear("past 100 %, no time is left", exposure.secondsLeft(), 0.0, 0.0);

  Exposure fresh;
  Block soft;
  soft.pa2 = earshot::pa2Of(80.0f);
  soft.levelDb = 80.0f;
  soft.clipped = false;
  for (int b = 0; b < earshot::BLOCKS_PER_SECOND; b++) fresh.add(soft);
  expectNear("at 80 dB a fresh week lasts 40 hours", fresh.secondsLeft() / 3600.0, 40.0, 0.01);
  expectTrue("80 dB is the fine zone", fresh.zone() == earshot::ZONE_FINE);

  Exposure resumed;
  resumed.reset(earshot::WEEK_ALLOWANCE_PA2S * 0.6);
  for (int second = 0; second < 300; second++) {
    for (int b = 0; b < earshot::BLOCKS_PER_SECOND; b++) resumed.add(loud);
    const Alert alert = resumed.takeAlert();
    if (alert != earshot::ALERT_NONE) {
      expectTrue("a week resumed at 60 % alerts next at 80 %, not again at 50 %", alert == earshot::ALERT_MOST);
      break;
    }
  }

  // The venue limit: 15 minutes averaging 100 dB or more. 101 dB for 20 minutes alerts once, at
  // minute 15; after 15 quiet minutes it alerts again in the next loud stretch.
  Exposure venue;
  Block over;
  over.pa2 = earshot::pa2Of(101.0f);
  over.levelDb = 101.0f;
  over.clipped = false;
  Block calm;
  calm.pa2 = earshot::pa2Of(60.0f);
  calm.levelDb = 60.0f;
  calm.clipped = false;
  std::vector<uint32_t> venueSeconds;
  for (uint32_t second = 0; second < 50 * 60; second++) {
    const bool loudNow = second < 20 * 60 || second >= 35 * 60;
    for (int b = 0; b < earshot::BLOCKS_PER_SECOND; b++) venue.add(loudNow ? over : calm);
    if (venue.takeAlert() == earshot::ALERT_VENUE) venueSeconds.push_back(second + 1);
  }
  expectNear("venue limit: 101 dB alerts at minute 15", venueSeconds.empty() ? 0 : venueSeconds[0], 900.0, 0.0);
  expectNear("venue limit: one alert per loud stretch, two stretches", (double)venueSeconds.size(), 2.0, 0.0);
  // 12 minutes at 101 dB and 3 quiet ones already average 100.03 dB, so the second alert
  // comes 12 minutes into the second stretch (minute 47), not 15.
  expectNear("venue limit: the second alert comes once the 15-minute average is back at 100 dB (minute 47)",
             venueSeconds.size() < 2 ? 0 : venueSeconds[1], 47.0 * 60.0, 0.0);

  expectTrue("zones: 69.9 quiet, 70 fine, 85 loud, 100 earplugs, ceiling over",
             earshot::zoneOf(69.9f, false) == earshot::ZONE_QUIET && earshot::zoneOf(70.0f, false) == earshot::ZONE_FINE &&
                 earshot::zoneOf(85.0f, false) == earshot::ZONE_LOUD && earshot::zoneOf(100.0f, false) == earshot::ZONE_PLUG &&
                 earshot::zoneOf(90.0f, true) == earshot::ZONE_OVER);

  // --- 4. microphone samples all the way to the dose ------------------------------------------
  // A 1 kHz sine at 100 dB (-20 dBFS) for 10 s is 10 / 1440 of the week: 0.694 %.
  Exposure chain;
  meter.reset();
  const double amplitude = FULL_SCALE * std::pow(10.0, -20.0 / 20.0);
  for (uint32_t n = 0; n < earshot::SAMPLE_RATE * 10; n++) {
    const int32_t sample = (int32_t)std::lround(amplitude * std::sin(2.0 * PI * 1000.0 * n / earshot::SAMPLE_RATE));
    if (meter.feed(sample)) chain.add(meter.block());
  }
  expectNear("samples to dose: 10 s of a 100 dB tone is 0.694 % of the week", chain.dosePercent(), 0.6944, 0.01);
  expectNear("samples to level: that tone reads 100 dB", chain.secondDb(), 100.0, 0.05);

  // --- report --------------------------------------------------------------------------------------
  int failed = 0;
  printf("{\n  \"checks\": [\n");
  for (size_t i = 0; i < checks.size(); i++) {
    if (!checks[i].pass) failed++;
    printf("    {\"name\": \"%s\", \"pass\": %s, \"got\": %.5g, \"wanted\": \"%s\"}%s\n", checks[i].name.c_str(),
           checks[i].pass ? "true" : "false", checks[i].got, checks[i].wanted.c_str(),
           i + 1 < checks.size() ? "," : "");
  }
  printf("  ],\n  \"passed\": %d,\n  \"failed\": %d,\n  \"a_weighting\": %s\n}\n", (int)checks.size() - failed, failed,
         curve.c_str());
  return failed ? 1 : 0;
}
