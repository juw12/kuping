// Earshot - the sound arithmetic. No Arduino, no pins, no clock of its own: the sketch and the
// host test on a computer both compile this one file, so what is tested is what runs.
//
// What it does with the microphone's samples (48,000 a second, 24 bit):
//   1. A-weighting, the curve sound level meters use for hearing (IEC 61672-1). Six first-order
//      filters in whole-number arithmetic, because the ESP32-C3 has no floating-point unit.
//      Against the standard's formula the filter is within 0.25 dB from 20 Hz to 10 kHz and
//      falls away above (-1.3 dB at 12.5 kHz); the microphone itself is specified to 15 kHz.
//   2. Every 125 ms: the mean square of the weighted samples, as a sound level in dB(A).
//   3. The sound dose: pressure squared times time, in Pa2s, against the weekly allowance of
//      WHO-ITU H.870 mode 1: 1.6 Pa2h, the same as 80 dB(A) for 40 hours.
//
// Microphone: INMP441. Its datasheet gives -26 dBFS for 94 dB SPL (minimum -29, maximum -23),
// so a full-scale sine is 120 dB SPL and one unit can read 3 dB off until it is calibrated.
#ifndef EARSHOT_CORE_H
#define EARSHOT_CORE_H

#include <math.h>
#include <stdint.h>

namespace earshot {

const uint32_t SAMPLE_RATE = 48000;
const uint32_t BLOCK_SAMPLES = 6000;           // 125 ms
const uint8_t BLOCKS_PER_SECOND = 8;
const float BLOCK_SECONDS = 0.125f;
const float FULL_SCALE_SINE_DB = 120.0f;       // INMP441: -26 dBFS at 94 dB SPL
const double REFERENCE_PA2 = 4.0e-10;          // (20 micropascal) squared
const double WEEK_ALLOWANCE_PA2S = 5760.0;     // 1.6 Pa2h, WHO-ITU H.870 mode 1
const float VENUE_LIMIT_DB = 100.0f;           // WHO venue standard 2022: 100 dB LAeq over 15 minutes
const float VENUE_REARM_DB = 97.0f;
const int32_t CLIP_LEVEL = 8220835;            // 98 % of 2^23
const uint8_t VENUE_MINUTES = 15;

// --- A-weighting ---------------------------------------------------------------------------
// Corner frequencies of the standard: 20.6 Hz (twice), 107.7 Hz, 737.9 Hz as high-pass,
// 12,194 Hz (twice) as low-pass. Coefficients in Q30 for 48 kHz, made by firmware/host_test/
// design_filter.py; the two low-pass sections are designed at 11,260 Hz, which is the corner
// that keeps the 48 kHz filter closest to the standard up to 10 kHz.
struct Section {
  bool highPass;
  int32_t pole;
  int32_t gain;
};

const Section A_SECTIONS[6] = {
    {true, 1070850480, 1072296152},
    {true, 1070850480, 1072296152},
    {true, 1058716594, 1066229209},
    {true, 974737686, 1024239755},
    {false, 52045117, 510848353},
    {false, 52045117, 510848353},
};
const int32_t A_OUTPUT_SCALE_Q16 = 82358;      // brings 1 kHz to exactly 0 dB
const uint8_t GUARD_BITS = 6;                  // samples are carried 64 times larger inside the filter

class AWeighting {
 public:
  AWeighting() { reset(); }

  void reset() {
    for (uint8_t i = 0; i < 6; i++) {
      lastIn_[i] = 0;
      lastOut_[i] = 0;
    }
  }

  // One 24-bit sample in, one A-weighted 24-bit sample out.
  int32_t step(int32_t sample24) {
    int64_t value = (int64_t)sample24 << GUARD_BITS;
    for (uint8_t i = 0; i < 6; i++) {
      const Section& section = A_SECTIONS[i];
      const int64_t difference = section.highPass ? value - lastIn_[i] : value + lastIn_[i];
      const int64_t sum = (int64_t)section.pole * lastOut_[i] + (int64_t)section.gain * difference;
      lastIn_[i] = value;
      value = (sum + ((int64_t)1 << 29)) >> 30;
      lastOut_[i] = value;
    }
    value = (value * A_OUTPUT_SCALE_Q16) >> 16;
    return (int32_t)(value >> GUARD_BITS);
  }

 private:
  int64_t lastIn_[6];
  int64_t lastOut_[6];
};

// --- one 125 ms block ----------------------------------------------------------------------
struct Block {
  double pa2;        // mean square sound pressure, Pa2, A-weighted
  float levelDb;     // the same as dB(A)
  bool clipped;      // the microphone hit its ceiling: the real level is higher than levelDb
};

inline float levelOf(double pa2) {
  if (pa2 <= 0.0) return 0.0f;
  return (float)(10.0 * log10(pa2 / REFERENCE_PA2));
}

inline double pa2Of(float levelDb) { return REFERENCE_PA2 * pow(10.0, levelDb / 10.0); }

class Meter {
 public:
  Meter() : calibrationDb_(0.0f) { reset(); }

  void reset() {
    filter_.reset();
    sumSquares_ = 0;
    count_ = 0;
    clipCount_ = 0;
    block_.pa2 = 0.0;
    block_.levelDb = 0.0f;
    block_.clipped = false;
  }

  // What this unit reads too low (+) or too high (-), found against a reference meter.
  void setCalibrationDb(float offset) { calibrationDb_ = offset; }
  float calibrationDb() const { return calibrationDb_; }

  // Feed one 24-bit sample. True when a block has just been completed.
  bool feed(int32_t sample24) {
    if (sample24 >= CLIP_LEVEL || sample24 <= -CLIP_LEVEL) clipCount_++;
    const int64_t weighted = filter_.step(sample24);
    sumSquares_ += (uint64_t)(weighted * weighted);
    count_++;
    if (count_ < BLOCK_SAMPLES) return false;

    // Full scale is 2^23, so a full-scale sine has a mean square of 2^45, and that is 120 dB.
    const double relative = ((double)sumSquares_ / (double)count_) / 35184372088832.0;
    const double fullScalePa2 = REFERENCE_PA2 * pow(10.0, (FULL_SCALE_SINE_DB + calibrationDb_) / 10.0);
    block_.pa2 = relative * fullScalePa2;
    block_.levelDb = levelOf(block_.pa2);
    block_.clipped = clipCount_ > 0;
    sumSquares_ = 0;
    count_ = 0;
    clipCount_ = 0;
    return true;
  }

  const Block& block() const { return block_; }

 private:
  AWeighting filter_;
  uint64_t sumSquares_;
  uint32_t count_;
  uint32_t clipCount_;
  float calibrationDb_;
  Block block_;
};

// --- what it adds up to --------------------------------------------------------------------
enum Zone {
  ZONE_QUIET,   // under 70 dB(A)
  ZONE_FINE,    // 70 to under 85
  ZONE_LOUD,    // 85 to under 100: the week's allowance is going
  ZONE_PLUG,    // 100 and over: earplugs, or step back
  ZONE_OVER     // the microphone is at its ceiling (about 120 dB): leave
};

enum Alert {
  ALERT_NONE = 0,
  ALERT_HALF,       // half of the week's allowance used
  ALERT_MOST,       // 80 %
  ALERT_ALL,        // 100 %, and again at every further 100 %
  ALERT_VENUE       // 15 minutes averaged 100 dB(A) or more
};

inline Zone zoneOf(float levelDb, bool clipped) {
  if (clipped) return ZONE_OVER;
  if (levelDb >= 100.0f) return ZONE_PLUG;
  if (levelDb >= 85.0f) return ZONE_LOUD;
  if (levelDb >= 70.0f) return ZONE_FINE;
  return ZONE_QUIET;
}

class Exposure {
 public:
  Exposure() { reset(0.0); }

  // dosePa2s: what was already used this week (kept in flash by the sketch).
  void reset(double dosePa2s) {
    dosePa2s_ = dosePa2s;
    secondSum_ = 0.0;
    secondBlocks_ = 0;
    secondClipped_ = false;
    secondPa2_ = 0.0;
    lastSecondClipped_ = false;
    minuteSum_ = 0.0;
    minuteSeconds_ = 0;
    minuteHead_ = 0;
    minutesKept_ = 0;
    for (uint8_t i = 0; i < VENUE_MINUTES; i++) minutes_[i] = 0.0;
    loudestDb_ = 0.0f;
    seconds_ = 0;
    pending_ = ALERT_NONE;
    venueArmed_ = true;
    nextDoseAlertPercent_ = alertStepAfter(dosePercent());
  }

  // Call once for every block the meter completes. True once a second.
  bool add(const Block& block) {
    dosePa2s_ += block.pa2 * BLOCK_SECONDS;
    secondSum_ += block.pa2;
    secondClipped_ = secondClipped_ || block.clipped;
    secondBlocks_++;
    if (secondBlocks_ < BLOCKS_PER_SECOND) return false;

    secondPa2_ = secondSum_ / BLOCKS_PER_SECOND;
    lastSecondClipped_ = secondClipped_;
    secondSum_ = 0.0;
    secondBlocks_ = 0;
    secondClipped_ = false;
    seconds_++;
    if (levelOf(secondPa2_) > loudestDb_) loudestDb_ = levelOf(secondPa2_);

    minuteSum_ += secondPa2_;
    minuteSeconds_++;
    if (minuteSeconds_ == 60) {
      minutes_[minuteHead_] = minuteSum_ / 60.0;
      minuteHead_ = (uint8_t)((minuteHead_ + 1) % VENUE_MINUTES);
      if (minutesKept_ < VENUE_MINUTES) minutesKept_++;
      minuteSum_ = 0.0;
      minuteSeconds_ = 0;
      checkVenue();
    }
    checkDose();
    return true;
  }

  float secondDb() const { return levelOf(secondPa2_); }
  bool secondClipped() const { return lastSecondClipped_; }
  Zone zone() const { return zoneOf(secondDb(), lastSecondClipped_); }
  float loudestDb() const { return loudestDb_; }
  uint32_t seconds() const { return seconds_; }
  double dosePa2s() const { return dosePa2s_; }
  float dosePercent() const { return (float)(100.0 * dosePa2s_ / WEEK_ALLOWANCE_PA2S); }

  // Average over the last full minutes, at most 15. Zero until one minute is complete.
  float venueDb() const {
    if (minutesKept_ == 0) return 0.0f;
    double sum = 0.0;
    for (uint8_t i = 0; i < minutesKept_; i++) sum += minutes_[i];
    return levelOf(sum / minutesKept_);
  }
  bool venueWindowFull() const { return minutesKept_ == VENUE_MINUTES; }

  // Seconds until the week's allowance is used up if it stays as loud as the last second.
  // 0 when it is already used up; a week (604,800 s) when it is too quiet to matter.
  uint32_t secondsLeft() const {
    const double left = WEEK_ALLOWANCE_PA2S - dosePa2s_;
    if (left <= 0.0) return 0;
    if (secondPa2_ <= 0.0) return 604800;
    const double seconds = left / secondPa2_;
    return seconds > 604800.0 ? 604800 : (uint32_t)seconds;
  }

  // The newest alert that has not been shown yet; asking clears it.
  Alert takeAlert() {
    const Alert alert = pending_;
    pending_ = ALERT_NONE;
    return alert;
  }

 private:
  static float alertStepAfter(float percent) {
    if (percent < 50.0f) return 50.0f;
    if (percent < 80.0f) return 80.0f;
    if (percent < 100.0f) return 100.0f;
    return (floorf(percent / 100.0f) + 1.0f) * 100.0f;
  }

  void checkDose() {
    const float percent = dosePercent();
    if (percent < nextDoseAlertPercent_) return;
    if (nextDoseAlertPercent_ == 50.0f) {
      pending_ = ALERT_HALF;
    } else if (nextDoseAlertPercent_ == 80.0f) {
      pending_ = ALERT_MOST;
    } else {
      pending_ = ALERT_ALL;
    }
    nextDoseAlertPercent_ = alertStepAfter(percent);
  }

  void checkVenue() {
    if (!venueWindowFull()) return;
    const float level = venueDb();
    if (venueArmed_ && level >= VENUE_LIMIT_DB) {
      pending_ = ALERT_VENUE;
      venueArmed_ = false;
    } else if (!venueArmed_ && level < VENUE_REARM_DB) {
      venueArmed_ = true;
    }
  }

  double dosePa2s_;
  double secondSum_;
  uint8_t secondBlocks_;
  bool secondClipped_;
  double secondPa2_;
  bool lastSecondClipped_;
  double minuteSum_;
  uint8_t minuteSeconds_;
  double minutes_[VENUE_MINUTES];
  uint8_t minuteHead_;
  uint8_t minutesKept_;
  float loudestDb_;
  uint32_t seconds_;
  Alert pending_;
  bool venueArmed_;
  float nextDoseAlertPercent_;
};

}  // namespace earshot

#endif
