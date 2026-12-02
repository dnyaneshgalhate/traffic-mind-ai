/*
  Traffic Mind AI - Arduino Uno R3 firmware (protocol TM1, firmware 1.0.0)

  The PC makes all AI / adaptive decisions. This firmware only:
    * drives 12 LEDs (N,S,E,W x red/amber/green),
    * validates every command (checksum, grammar, conflicting greens, break-before-make),
    * acknowledges (ACK) or rejects (NAK) each command,
    * fails safe to ALL-RED on boot, reset, loss of communication, or unsafe commands.

  Pin map (see docs/WIRING.md). LED pins sink/source < 20 mA each through 220-330 ohm resistors.
    N: R=D2  A=D3  G=D4
    S: R=D5  A=D6  G=D7
    E: R=D8  A=D9  G=D10
    W: R=D11 A=D12 G=A0 (D14)
    D13 (on-board LED): status  - fast blink = SAFE, steady on = RUN, double-flash = ESTOP
*/
#include "tm_core.h"

#define TM_ACTIVE_HIGH 1  // set to 0 if LEDs are wired anode-to-+5V (active low)

#if TM_ACTIVE_HIGH
#define LED_ON HIGH
#define LED_OFF LOW
#else
#define LED_ON LOW
#define LED_OFF HIGH
#endif

static const uint8_t PINS[4][3] = {
  {2, 3, 4},      // N: R, A, G
  {5, 6, 7},      // S
  {8, 9, 10},     // E
  {11, 12, A0},   // W
};
static const uint8_t STATUS_PIN = 13;

static tmind::Core core;
static uint8_t shown[4] = {255, 255, 255, 255};
static char line[72];
static uint8_t lineLen = 0;
static bool overflow = false;
static char out[80];

static void drive() {
  const uint8_t* st = core.state();
  // Break-before-make at pin level: switch everything that turns OFF first, then what turns ON.
  for (uint8_t i = 0; i < 4; i++) {
    if (shown[i] == st[i]) continue;
    for (uint8_t c = 0; c < 3; c++)
      if (c != st[i]) digitalWrite(PINS[i][c], LED_OFF);
  }
  for (uint8_t i = 0; i < 4; i++) {
    if (shown[i] == st[i]) continue;
    digitalWrite(PINS[i][st[i]], LED_ON);
    shown[i] = st[i];
  }
}

static void sendOut() {
  if (out[0]) Serial.print(out);
}

void setup() {
  // Safe startup: drive all-red immediately.
  for (uint8_t i = 0; i < 4; i++)
    for (uint8_t c = 0; c < 3; c++) {
      pinMode(PINS[i][c], OUTPUT);
      digitalWrite(PINS[i][c], LED_OFF);
    }
  pinMode(STATUS_PIN, OUTPUT);
  Serial.begin(115200);
  core.begin(millis());
  drive();
}

void loop() {
  uint32_t now = millis();
  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\n') {
      if (!overflow && lineLen > 0) {
        line[lineLen] = 0;
        core.handleLine(line, now, out, sizeof(out));
        sendOut();
      } else if (overflow) {
        core.handleLine("$", now, out, sizeof(out));  // counts as a bad frame, replies BADFRAME
        sendOut();
      }
      lineLen = 0;
      overflow = false;
    } else if (ch != '\r') {
      if (lineLen < sizeof(line) - 1) line[lineLen++] = ch;
      else overflow = true;
    }
  }
  core.update(now, out, sizeof(out));
  sendOut();
  drive();

  // status LED
  bool on = false;
  switch (core.mode()) {
    case tmind::RUN: on = true; break;
    case tmind::SAFE: on = ((now / 125) % 2) == 0; break;
    case tmind::ESTOP: { uint16_t p = now % 1000; on = (p < 100) || (p > 200 && p < 300); break; }
  }
  digitalWrite(STATUS_PIN, on ? HIGH : LOW);
}
