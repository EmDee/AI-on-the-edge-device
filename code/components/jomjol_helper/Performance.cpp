#include "Performance.h"
#include "esp_heap_caps.h"
#include "lwip/tcpip.h"
#include "lwip/priv/tcp_priv.h"

namespace perf {
Timing requests, previewSend, fileSend, sdRead, logWrite, roundTime, flowWakeLate;
Counter requestErrors{0}, previewBytes{0};
static Timing timerLate, tcpipDelay;
static Counter sockets{0}, peakSockets{0}, connected{0}, queued{0}, peakQueued{0};
static Counter fullSamples{0}, peakSegments{0}, retries{0}, missed{0};
static Counter rtoSamples{0}, recoverySamples{0}, maxRetries{0}, zeroWindowSamples{0};
static std::atomic<bool> pending{false};
static int64_t posted;

static void maximum(Counter &value, uint32_t sample)
{
    uint32_t previous = value.load();
    while (sample > previous && !value.compare_exchange_weak(previous, sample)) {}
}

void Timing::record(int64_t us)
{
    const uint32_t ms = (us + 500) / 1000;
    last = ms;
    maximum(peak, ms);
    ++count;
}

void connections(unsigned n)
{
    sockets = n;
    maximum(peakSockets, n);
}

// ESP-IDF 5.4 lwIP exposes the TCP list internally. Only traverse it on
// the TCP/IP task. Keep aggregate counts only, never retain PCB pointers.
static void sampleTcp(void *)
{
    tcpipDelay.record(esp_timer_get_time() - posted);
    unsigned clients = 0, bytes = 0, segments = 0;
    bool full = false, retrying = false;
    bool timedOut = false, fastRecovery = false, zeroWindow = false;
    for (auto *pcb = tcp_active_pcbs; pcb; pcb = pcb->next) {
        if (pcb->local_port != 80 || pcb->state != ESTABLISHED) continue;
        ++clients;
        bytes += TCP_SND_BUF - tcp_sndbuf(pcb);
        segments += tcp_sndqueuelen(pcb);
        full |= tcp_sndbuf(pcb) == 0;
        retrying |= pcb->nrtx > 0;
        maximum(maxRetries, pcb->nrtx);
        timedOut |= (pcb->flags & TF_RTO) != 0;
        fastRecovery |= (pcb->flags & TF_INFR) != 0;
        zeroWindow |= pcb->snd_wnd == 0;
    }
    connected = clients;
    queued = bytes;
    maximum(peakQueued, bytes);
    maximum(peakSegments, segments);
    if (full) ++fullSamples;
    if (retrying) ++retries;
    if (timedOut) ++rtoSamples;
    if (fastRecovery) ++recoverySamples;
    if (zeroWindow) ++zeroWindowSamples;
    pending = false;
}

static constexpr int64_t intervalUs = 1000000;
static void tick(void *)
{
    static int64_t last = 0;
    const auto now = esp_timer_get_time();
    if (last) timerLate.record(now - last > intervalUs ? now - last - intervalUs : 0);
    last = now;
    if (pending.exchange(true)) {
        ++missed;
        return;
    }
    posted = now;
    if (tcpip_try_callback(sampleTcp, nullptr) != ERR_OK) {
        pending = false;
        ++missed;
    }
}

void startSampling()
{
    static esp_timer_handle_t timer = nullptr;
    if (timer) return;
    esp_timer_create_args_t args = {};
    args.callback = tick;
    args.name = "web_stats";
    args.skip_unhandled_events = true;
    if (esp_timer_create(&args, &timer) == ESP_OK &&
        esp_timer_start_periodic(timer, intervalUs) != ESP_OK) {
        esp_timer_delete(timer);
        timer = nullptr;
    }
}

// /metrics?detail=1 is opt-in. The dashboard reads only the default payload.
void appendMetrics(std::string &out)
{
    auto add = [&](const std::string &name, uint32_t value) {
        out += "ai_on_the_edge_device_" + name + " " + std::to_string(value) + "\n";
    };
    auto timing = [&](const std::string &name, const Timing &s) {
        add(name + "_total", s.count);
        add(name + "_last_ms", s.last);
        add(name + "_max_ms", s.peak);
    };
    timing("http_request", requests);
    timing("preview_send", previewSend);
    timing("file_chunk_send", fileSend);
    timing("sd_read", sdRead);
    timing("sd_log_write", logWrite);
    timing("round_duration", roundTime);
    timing("flow_wake_lateness", flowWakeLate);
    timing("timer_lateness", timerLate);
    timing("tcpip_dispatch", tcpipDelay);
    add("http_handler_errors_total", requestErrors);
    add("http_sockets", sockets);
    add("http_sockets_max", peakSockets);
    add("preview_bytes", previewBytes);
    add("tcp_http_established", connected);
    add("tcp_http_queued_bytes", queued);
    add("tcp_http_queued_max_bytes", peakQueued);
    add("tcp_http_queue_max_pbufs", peakSegments);
    add("tcp_send_buffer_bytes_per_connection", TCP_SND_BUF);
    add("tcp_http_full_samples_total", fullSamples);
    add("tcp_http_retry_samples_total", retries);
    add("tcp_http_rto_samples_total", rtoSamples);
    add("tcp_http_fast_recovery_samples_total", recoverySamples);
    add("tcp_http_zero_window_samples_total", zeroWindowSamples);
    add("tcp_http_max_consecutive_retries", maxRetries);
    add("tcpip_skipped_samples_total", missed);
    multi_heap_info_t info;
    heap_caps_get_info(&info, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    add("internal_heap_free_bytes", info.total_free_bytes);
    add("internal_heap_largest_bytes", info.largest_free_block);
    add("internal_heap_min_free_bytes", info.minimum_free_bytes);
    add("internal_heap_fragmentation_percent", info.total_free_bytes ?
        100 - 100 * info.largest_free_block / info.total_free_bytes : 0);
    add("psram_largest_bytes", heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM));
}
}
