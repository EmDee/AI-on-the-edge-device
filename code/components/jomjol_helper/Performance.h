#pragma once

#include <atomic>
#include <cstdint>
#include <string>
#include "esp_timer.h"

namespace perf {
using Counter = std::atomic<uint32_t>;

struct Timing {
    Counter count{0}, last{0}, peak{0};
    void record(int64_t us);
};

class Timer {
    Timing &stat;
    int64_t start = esp_timer_get_time();
public:
    explicit Timer(Timing &s) : stat(s) {}
    ~Timer() { stat.record(esp_timer_get_time() - start); }
};

extern Timing requests, previewSend, fileSend, sdRead, logWrite, roundTime, flowWakeLate;
extern Counter requestErrors, previewBytes;
void connections(unsigned n);
void startSampling();
void appendMetrics(std::string &out);
}
