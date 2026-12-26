// Left Pod 배선. 실제 기판과 맞는지 확인한 뒤 PINS_CONFIRMED를 1로 바꾼다.
#pragma once

#ifndef PINS_CONFIRMED
#define PINS_CONFIRMED 0
#endif

#define PIN_LED 4         // 주소형 LED(WS2812 계열) 데이터
#define PIN_BUZZER 5
#define PIN_VIBRATION 6   // 진동 모터 드라이버(트랜지스터) 입력
#define PIN_BUTTON 7      // 누르면 GND

#define NUM_LEDS 8
#define LED_ORDER GRB
#define LED_BRIGHTNESS 80  // 0~255. 8개를 모두 켜므로 USB 전류를 생각해 낮게 둔다

#define BUZZER_PASSIVE 1   // 1: 수동 부저(주파수 필요), 0: 능동 부저(켜면 울림)
#define BUZZER_HZ 2700
