// Earshot - firmware for the ESP32-C3 SuperMini.
//
// COMPILED (12 Dec 2026, arduino-cli 1.6.0, esp32:esp32 3.3.13, esp32c3, USB CDC On Boot on: no error)
// but never run on a board. The sound arithmetic it calls (EarshotCore.h) is tested on a computer;
// this file, which talks to the pins, is not. Written for ESP32 Arduino core 3.x (ESP_I2S, rgbLedWrite).
// Libraries: Adafruit SSD1306, Adafruit GFX Library.
//
// Wiring (same board, screen, touch pad, motor stage and charger as Clink, plus a microphone and a light):
//   OLED SSD1306 0.96" I2C : SDA -> GPIO6, SCL -> GPIO7, VCC -> 3V3, GND -> GND
//   TTP223 touch pad       : OUT -> GPIO3 (HIGH while touched), VCC -> 3V3
//   Haptic coin motor      : GPIO10 -> 1 k -> S8050 base (10 k base to GND), motor on the collector
//   INMP441 microphone     : SCK -> GPIO4, WS -> GPIO5, SD -> GPIO1, L/R -> GND, GND -> GND,
//                            VDD -> GPIO21 (the pin powers it, 2.2 mA, so it is off while asleep)
//   WS2812B light          : DIN -> GPIO20, VDD -> 3V3, GND -> GND (it stands in a window in the
//                            front and is seen directly, so it is run dim)
//   Battery voltage        : battery + -> 220 k -> GPIO0 -> 220 k -> GND
//
// One pad does everything: tap = next screen, hold 3 s = sleep, hold 8 s on the WEEK screen = new week.
// Over USB (115200): "?" status, "cal 1.5" sets this unit's correction in dB, "week" starts a new week.
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <ESP_I2S.h>
#include <Preferences.h>
#include <WiFi.h>
#include <Wire.h>
#include <esp_sleep.h>

#include "EarshotCore.h"

const uint8_t PIN_BATTERY = 0;
const uint8_t PIN_I2S_SD = 1;
const uint8_t PIN_TOUCH = 3;   // must be GPIO0-5 to wake the C3 from deep sleep
const uint8_t PIN_I2S_SCK = 4;
const uint8_t PIN_I2S_WS = 5;
const uint8_t PIN_SDA = 6;
const uint8_t PIN_SCL = 7;
const uint8_t PIN_HAPTIC = 10;
const uint8_t PIN_LED = 20;
const uint8_t PIN_MIC_POWER = 21;

const uint32_t HOLD_SLEEP_MS = 3000;
const uint32_t HOLD_NEW_WEEK_MS = 8000;
const uint32_t SAVE_EVERY_S = 300;
const uint32_t QUIET_SLEEP_S = 1800;    // half an hour under 60 dB and untouched: go to sleep
const float QUIET_SLEEP_DB = 60.0f;
const uint16_t CHUNK = 480;             // 10 ms of samples per read

enum Screen { SCREEN_LIVE, SCREEN_WEEK, SCREEN_PEAK, SCREEN_COUNT };

Adafruit_SSD1306 display(128, 64, &Wire, -1);
I2SClass i2s;
Preferences store;
earshot::Meter meter;
earshot::Exposure exposure;

int32_t samples[CHUNK];
Screen screen = SCREEN_LIVE;
bool touchWas = false;
uint32_t touchSince = 0;
bool holdHandled = false;
uint32_t lastSaveSecond = 0;
uint32_t quietSeconds = 0;
uint32_t messageUntil = 0;
const char* message = "";
bool blinkOn = false;

void buzz(uint8_t times, uint16_t onMs, uint16_t offMs) {
  for (uint8_t i = 0; i < times; i++) {
    digitalWrite(PIN_HAPTIC, HIGH);
    delay(onMs);
    digitalWrite(PIN_HAPTIC, LOW);
    if (i + 1 < times) delay(offMs);
  }
}

void showMessage(const char* text, uint32_t forMs) {
  message = text;
  messageUntil = millis() + forMs;
}

uint8_t batteryPercent() {
  const uint32_t millivolts = analogReadMilliVolts(PIN_BATTERY) * 2;
  if (millivolts >= 4150) return 100;
  if (millivolts <= 3300) return 0;
  return (uint8_t)((millivolts - 3300) * 100 / 850);
}

void saveDose() {
  store.putDouble("dose", exposure.dosePa2s());
  lastSaveSecond = exposure.seconds();
}

void newWeek() {
  exposure.reset(0.0);
  saveDose();
  showMessage("NEW WEEK", 2000);
  buzz(1, 300, 0);
}

void goToSleep() {
  saveDose();
  display.clearDisplay();
  display.display();
  display.ssd1306_command(SSD1306_DISPLAYOFF);
  rgbLedWrite(PIN_LED, 0, 0, 0);
  i2s.end();
  digitalWrite(PIN_MIC_POWER, LOW);
  digitalWrite(PIN_HAPTIC, LOW);
  while (digitalRead(PIN_TOUCH) == HIGH) delay(20);   // a finger still on the pad would wake it at once
  esp_deep_sleep_enable_gpio_wakeup(1ULL << PIN_TOUCH, ESP_GPIO_WAKEUP_GPIO_HIGH);
  esp_deep_sleep_start();
}

void showLight() {
  blinkOn = !blinkOn;
  if (exposure.dosePercent() >= 100.0f && blinkOn) {
    rgbLedWrite(PIN_LED, 10, 0, 10);                  // the week is used up
    return;
  }
  switch (exposure.zone()) {
    case earshot::ZONE_QUIET: rgbLedWrite(PIN_LED, 0, 0, 0); break;
    case earshot::ZONE_FINE:  rgbLedWrite(PIN_LED, 0, 4, 0); break;
    case earshot::ZONE_LOUD:  rgbLedWrite(PIN_LED, 10, 5, 0); break;
    case earshot::ZONE_PLUG:  rgbLedWrite(PIN_LED, 16, 0, 0); break;
    case earshot::ZONE_OVER:  rgbLedWrite(PIN_LED, blinkOn ? 24 : 0, 0, 0); break;
  }
}

const char* zoneWord() {
  switch (exposure.zone()) {
    case earshot::ZONE_QUIET: return "QUIET";
    case earshot::ZONE_FINE:  return "FINE";
    case earshot::ZONE_LOUD:  return "LOUD";
    case earshot::ZONE_PLUG:  return "PLUG IN";
    default:                 return "TOO LOUD";
  }
}

void printTimeLeft() {
  const uint32_t left = exposure.secondsLeft();
  if (left == 0) {
    display.print("0 MIN LEFT");
  } else if (left < 90) {
    display.printf("%lu S LEFT", (unsigned long)left);
  } else if (left < 2 * 3600) {
    display.printf("%lu MIN LEFT", (unsigned long)(left / 60));
  } else if (left < 100 * 3600) {
    display.printf("%lu H LEFT", (unsigned long)(left / 3600));
  } else {
    display.print("ALL WEEK");
  }
}

void drawDoseBar() {
  const float percent = exposure.dosePercent();
  const int16_t filled = (int16_t)(percent >= 100.0f ? 124 : percent * 1.24f);
  display.drawRect(0, 56, 128, 8, SSD1306_WHITE);
  display.fillRect(2, 58, filled, 4, SSD1306_WHITE);
}

void drawScreen() {
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  if (millis() < messageUntil) {
    display.setTextSize(2);
    display.setCursor(0, 24);
    display.print(message);
    display.display();
    return;
  }
  if (screen == SCREEN_LIVE) {
    display.setTextSize(4);
    display.setCursor(0, 0);
    if (exposure.secondClipped()) {
      display.print("120+");
    } else {
      display.printf("%3d", (int)lroundf(exposure.secondDb()));
      display.setTextSize(1);
      display.setCursor(78, 0);
      display.print("dB(A)");
    }
    display.setTextSize(1);
    display.setCursor(78, 14);
    display.print(zoneWord());
    display.setCursor(0, 40);
    printTimeLeft();
    drawDoseBar();
  } else if (screen == SCREEN_WEEK) {
    display.setTextSize(1);
    display.setCursor(0, 0);
    display.print("THIS WEEK'S SOUND");
    display.setTextSize(3);
    display.setCursor(0, 14);
    display.printf("%d%%", (int)lroundf(exposure.dosePercent()));
    display.setTextSize(1);
    display.setCursor(0, 44);
    display.printf("BATTERY %u%%  HOLD=NEW", batteryPercent());
    drawDoseBar();
  } else {
    display.setTextSize(1);
    display.setCursor(0, 0);
    display.print("LOUDEST SECOND");
    display.setTextSize(2);
    display.setCursor(0, 10);
    display.printf("%d dB", (int)lroundf(exposure.loudestDb()));
    display.setTextSize(1);
    display.setCursor(0, 32);
    display.print("LAST 15 MIN (LIMIT 100)");
    display.setTextSize(2);
    display.setCursor(0, 44);
    if (exposure.venueDb() > 0.0f) {
      display.printf("%d dB", (int)lroundf(exposure.venueDb()));
    } else {
      display.print("--");
    }
  }
  display.display();
}

void handleAlert() {
  switch (exposure.takeAlert()) {
    case earshot::ALERT_HALF:
      showMessage("HALF USED", 3000);
      buzz(1, 250, 0);
      break;
    case earshot::ALERT_MOST:
      showMessage("80% USED", 3000);
      buzz(2, 250, 150);
      break;
    case earshot::ALERT_ALL:
      showMessage("WEEK USED", 4000);
      buzz(3, 400, 200);
      break;
    case earshot::ALERT_VENUE:
      showMessage("15 MIN>100", 4000);
      buzz(2, 500, 200);
      break;
    default:
      break;
  }
}

void handleTouch() {
  const bool touched = digitalRead(PIN_TOUCH) == HIGH;
  const uint32_t now = millis();
  if (touched && !touchWas) {
    touchSince = now;
    holdHandled = false;
  }
  if (touched && !holdHandled) {
    const uint32_t held = now - touchSince;
    if (screen == SCREEN_WEEK && held >= HOLD_NEW_WEEK_MS) {
      holdHandled = true;
      newWeek();
    } else if (screen != SCREEN_WEEK && held >= HOLD_SLEEP_MS) {
      holdHandled = true;
      showMessage("SLEEP", 800);
      drawScreen();
      delay(800);
      goToSleep();
    }
  }
  if (!touched && touchWas && !holdHandled) {
    if (now - touchSince >= HOLD_SLEEP_MS) {
      goToSleep();                                    // WEEK screen, held 3 to 8 s, then let go
    } else {
      screen = (Screen)((screen + 1) % SCREEN_COUNT);
      drawScreen();
    }
  }
  if (touched) quietSeconds = 0;
  touchWas = touched;
}

void handleSerial() {
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line == "?") {
    Serial.printf("level %.1f dB(A), week %.1f %%, loudest %.1f, 15 min %.1f, correction %+.1f dB, battery %u %%\n",
                  exposure.secondDb(), exposure.dosePercent(), exposure.loudestDb(), exposure.venueDb(),
                  meter.calibrationDb(), batteryPercent());
  } else if (line.startsWith("cal ")) {
    const float offset = line.substring(4).toFloat();
    if (offset >= -6.0f && offset <= 6.0f) {
      meter.setCalibrationDb(offset);
      store.putFloat("cal", offset);
      Serial.printf("correction set to %+.1f dB\n", offset);
    } else {
      Serial.println("correction must be between -6 and 6 dB");
    }
  } else if (line == "week") {
    newWeek();
    Serial.println("new week");
  } else {
    Serial.println("commands: ?   cal <dB>   week");
  }
}

void setup() {
  setCpuFrequencyMhz(80);
  WiFi.mode(WIFI_OFF);                                // the radio is never used
  Serial.begin(115200);
  pinMode(PIN_TOUCH, INPUT);
  pinMode(PIN_HAPTIC, OUTPUT);
  digitalWrite(PIN_HAPTIC, LOW);
  pinMode(PIN_MIC_POWER, OUTPUT);
  digitalWrite(PIN_MIC_POWER, HIGH);
  rgbLedWrite(PIN_LED, 0, 0, 0);

  store.begin("earshot", false);
  meter.setCalibrationDb(store.getFloat("cal", 0.0f));
  exposure.reset(store.getDouble("dose", 0.0));

  Wire.begin(PIN_SDA, PIN_SCL);
  if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    // No screen found: the light shows blue so the fault is visible, and counting goes on.
    rgbLedWrite(PIN_LED, 0, 0, 12);
    delay(1500);
  }
  display.clearDisplay();
  display.display();

  delay(100);                                         // the microphone needs 85 ms after power-up
  i2s.setPins(PIN_I2S_SCK, PIN_I2S_WS, -1, PIN_I2S_SD);
  if (!i2s.begin(I2S_MODE_STD, earshot::SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    showMessage("NO MIC", 60000);
    drawScreen();
  }
  buzz(1, 120, 0);
}

void loop() {
  const size_t got = i2s.readBytes((char*)samples, sizeof(samples));
  const size_t count = got / sizeof(int32_t);
  for (size_t i = 0; i < count; i++) {
    // 24 bits of sound sit in the top of each 32-bit word
    if (!meter.feed(samples[i] >> 8)) continue;
    if (!exposure.add(meter.block())) continue;

    // once a second
    handleAlert();
    showLight();
    drawScreen();
    quietSeconds = exposure.secondDb() < QUIET_SLEEP_DB ? quietSeconds + 1 : 0;
    if (exposure.seconds() - lastSaveSecond >= SAVE_EVERY_S) saveDose();
    if (quietSeconds >= QUIET_SLEEP_S) goToSleep();
  }
  handleTouch();
  handleSerial();
}
