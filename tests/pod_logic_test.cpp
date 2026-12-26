#include "../firmware/pod/pod_logic.h"

#include <cstdio>
#include <cstdlib>

#define CHECK(x) do { if (!(x)) { std::printf("실패 %d줄: %s\n", __LINE__, #x); std::exit(1); } } while (0)

static bool isColor(PodOut o, int r, int g, int b) { return o.r == r && o.g == g && o.b == b; }

// from부터 ms 동안 부저가 울린 시간
static uint32_t beeps(PodLogic& p, uint32_t from, uint32_t ms) {
  uint32_t on = 0;
  for (uint32_t t = from; t < from + ms; t++) on += p.output(t).buzzer;
  return on;
}

int main() {
  {  // 켠 뒤 신호가 없으면 1.5초 뒤 고장
    PodLogic p;
    CHECK(isColor(p.output(1500), 0, 0, 0));
    CHECK(isColor(p.output(1501), 0, 0, 255) && p.output(1501).buzzer);
    CHECK(isColor(p.output(1650), 0, 0, 0));
  }
  {  // 단계별 출력
    PodLogic p;
    p.feed(0, false, 100);
    CHECK(isColor(p.output(100), 0, 255, 0) && beeps(p, 100, 1000) == 0);
    p.feed(1, false, 200);
    CHECK(isColor(p.output(200), 255, 150, 0) && beeps(p, 200, 1000) == 0);
    p.feed(2, false, 300);
    CHECK(isColor(p.output(300), 255, 0, 0) && p.output(300).buzzer && p.output(300).vibration);
    p.feed(3, false, 400);
    CHECK(isColor(p.output(400), 0, 0, 255) && beeps(p, 400, 1000) == 0);
    p.feed(3, true, 500);
    CHECK(p.output(500).buzzer && beeps(p, 500, 1000) == 80 && !p.output(500).vibration);
  }
  {  // 위험 신호가 0.5초마다 반복돼도 부저 박자가 처음부터 다시 시작하지 않는다
    PodLogic p;
    p.feed(2, false, 1000);
    CHECK(!p.output(1200).buzzer);
    p.feed(2, false, 1200);
    CHECK(!p.output(1200).buzzer && p.output(1230).buzzer);
  }
  {  // 끊겼다가 돌아오면 바로 그 단계로. 모르는 값은 신호로 치지 않는다
    PodLogic p;
    p.feed(0, false, 1000);
    CHECK(!p.feed(9, false, 2000) && !p.feed(-1, false, 2000));
    CHECK(isColor(p.output(2501), 0, 0, 255));
    p.feed(2, false, 2600);
    CHECK(isColor(p.output(2600), 255, 0, 0) && p.output(2600).buzzer);
  }
  {  // millis()가 49.7일 뒤 0으로 돌아가도 정상
    PodLogic p;
    p.feed(1, false, 0xFFFFFF00u);
    CHECK(isColor(p.output(0x00000100u), 255, 150, 0));
  }
  return 0;
}
