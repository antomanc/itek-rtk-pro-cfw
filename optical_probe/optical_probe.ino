// ESP32 offline capture. No display connections. ADC samples require an external sensor.
// Serial "s" arms the buffer. GPIO 32 (active low) is an optional trigger input.
#include <Arduino.h>
constexpr int adcPin = 34, triggerPin = 32;
struct Sample { uint32_t us; uint16_t adc; uint8_t trigger; };
static Sample buf[8192];

void setup() {
  Serial.begin(921600);
  pinMode(triggerPin, INPUT_PULLUP);
  analogReadResolution(12);
  analogRead(adcPin);
}
void loop() {
  if (Serial.read() != 's') { delay(1); return; }
  uint32_t start = micros();
  for (auto &s : buf) {
    s.us = micros() - start;
    s.trigger = digitalRead(triggerPin) == LOW;
    s.adc = analogRead(adcPin);
    while (micros() - start - s.us < 25) {}
  }
  Serial.println("us,adc,trigger");
  for (const auto &s : buf) Serial.printf("%u,%u,%u\n", s.us, s.adc, s.trigger);
  Serial.println("END");
}
