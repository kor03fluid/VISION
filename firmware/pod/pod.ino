// Left Pod (ESP32-C3). 라이브러리: ArduinoJson 7, FastLED 3
// PC → Pod  {"s":2,"n":153}   s 단계, n 순번, 확인 필요이면서 손이 가까우면 "h":1
// Pod → PC  {"b":1}           버튼을 누름(PC가 주의 음성만 10초 끈다. 위험 부저는 끌 수 없다)
#include <ArduinoJson.h>
#include <FastLED.h>

#include "config.h"
#include "pod_logic.h"

#if !PINS_CONFIRMED
#error "config.h의 핀 번호를 실제 Left Pod 배선과 맞춘 뒤 PINS_CONFIRMED를 1로 바꾸세요"
#endif

static CRGB leds[NUM_LEDS];
static PodLogic logic;

static void setBuzzer(bool on) {
  static bool was = false;
  if (on == was) return;
  was = on;
#if BUZZER_PASSIVE
  ledcWriteTone(PIN_BUZZER, on ? BUZZER_HZ : 0);
#else
  digitalWrite(PIN_BUZZER, on);
#endif
}

static void setLeds(const PodOut& o) {
  static CRGB was(1, 2, 3);
  const CRGB c(o.r, o.g, o.b);
  if (c == was) return;
  was = c;
  fill_solid(leds, NUM_LEDS, c);
  FastLED.show();
}

static void handleLine(const char* line, uint32_t now) {
  JsonDocument doc;
  if (deserializeJson(doc, line) || !doc["s"].is<int>()) return;  // 깨진 줄은 신호로 치지 않는다
  logic.feed(doc["s"], doc["h"] == 1, now);
}

static void readSerial(uint32_t now) {
  static char line[96];
  static size_t n = 0;
  static bool overflow = false;
  while (Serial.available()) {
    const char c = Serial.read();
    if (c == '\n') {
      line[n] = 0;
      if (!overflow) handleLine(line, now);
      n = 0;
      overflow = false;
    } else if (n < sizeof(line) - 1) {
      line[n++] = c;
    } else {
      overflow = true;
    }
  }
}

static void readButton(uint32_t now) {
  static bool stable = false, last = false;
  static uint32_t since = 0;
  const bool down = digitalRead(PIN_BUTTON) == LOW;
  if (down != last) {
    last = down;
    since = now;
  } else if (down != stable && now - since >= 30) {
    stable = down;
    if (stable) Serial.println("{\"b\":1}");
  }
}

void setup() {
  Serial.begin(115200);
#if ARDUINO_USB_CDC_ON_BOOT
  Serial.setTxTimeoutMs(0);  // PC가 안 읽어도 경고가 멈추지 않게
#endif
  pinMode(PIN_VIBRATION, OUTPUT);
  pinMode(PIN_BUTTON, INPUT_PULLUP);
#if BUZZER_PASSIVE
  ledcAttach(PIN_BUZZER, BUZZER_HZ, 10);
  ledcWriteTone(PIN_BUZZER, 0);
#else
  pinMode(PIN_BUZZER, OUTPUT);
#endif
  FastLED.addLeds<WS2812B, PIN_LED, LED_ORDER>(leds, NUM_LEDS);
  FastLED.setBrightness(LED_BRIGHTNESS);
}

void loop() {
  const uint32_t now = millis();
  readSerial(now);
  readButton(now);
  const PodOut o = logic.output(now);
  setLeds(o);
  setBuzzer(o.buzzer);
  digitalWrite(PIN_VIBRATION, o.vibration);
  delay(5);
}
