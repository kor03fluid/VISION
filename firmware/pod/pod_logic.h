// 신호 → LED, 부저, 진동. 보드 없이 시험할 수 있게 하드웨어 호출을 넣지 않는다.
#pragma once
#include <stdint.h>

struct PodOut {
  uint8_t r, g, b;
  bool buzzer, vibration;
};

class PodLogic {
 public:
  static constexpr uint32_t LOST_MS = 1500;  // 이 시간 동안 신호가 없으면 고장

  // s: 0 정상, 1 주의, 2 위험, 3 확인 필요. 모르는 값은 무시하고 false
  bool feed(int s, bool handNear, uint32_t now) {
    if (s < 0 || s > 3) return false;
    if (s != level_ || handNear != hand_) changed_ = now;
    level_ = s;
    hand_ = handNear;
    last_ = now;
    seen_ = true;
    return true;
  }

  PodOut output(uint32_t now) {
    if (!lost_ && now - last_ > LOST_MS) {  // 켜진 직후에도 1.5초까지는 기다린다
      lost_ = true;
      changed_ = now;
    } else if (lost_ && now - last_ <= LOST_MS) {
      lost_ = false;
      changed_ = now;
    }
    const uint32_t t = now - changed_;
    if (lost_) {  // 고장: 파랑 빠른 깜빡임 + 2초마다 짧게
      const bool on = t % 200 < 100;
      return {0, 0, uint8_t(on ? 255 : 0), t % 2000 < 80, false};
    }
    if (!seen_) return {0, 0, 0, false, false};
    switch (level_) {
      case 1: return {255, 150, 0, false, false};
      case 2: return {255, 0, 0, t % 230 < 150, true};
      case 3: return {0, 0, 255, hand_ && t % 1000 < 80, false};
      default: return {0, 255, 0, false, false};
    }
  }

 private:
  int level_ = -1;
  bool hand_ = false, seen_ = false, lost_ = false;
  uint32_t last_ = 0, changed_ = 0;
};
