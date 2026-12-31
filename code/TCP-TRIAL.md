# ESP32-CAM HTTP transfer experiment

Build with `pio run -e esp32cam-tcp`. This environment raises lwIP's
per-connection TCP send buffer from four to eight 1,440-byte segments
for all connections. Ordinary requests use the server's standard sender.

Use GET on `/img_tmp/alg_roi.jpg` or `/flow_overview.jpg` with exactly one
of the following queries. Check the returned `X-TX-Profile` header and
validate the complete body before comparing times.

| Query | Sender |
| --- | --- |
| `?tx=wide` | Standard, with the larger buffer |
| `?tx=pace` | Writes up to one segment and sleeps 20 ms after each full write |
| `?tx=limit` | Allows two segments of outstanding data including response headers, polling every 20 ms and timing out after 5 s per write |

The limiter supports IPv4 clients including IPv4-mapped addresses. The
send override is scoped to the current handler on the plain HTTP server.
Recheck the private lwIP PCB layout and HTTPD default send symbol when
changing ESP-IDF from 5.4.1. The limiter delays the HTTP handler and can
block unrelated requests, so use it only in controlled comparisons.

At `/metrics?detail=1`, the full-buffer, retry, timeout recovery, fast
recovery and zero-window counters count one-second observations across
all established port 80 sessions. They can overlap and miss short events.
They do not measure packet loss. Maximum consecutive retries is a sampled
high-water mark since boot. Record deltas across each transfer and check
uptime, signal, concurrent sessions and free internal RAM.
