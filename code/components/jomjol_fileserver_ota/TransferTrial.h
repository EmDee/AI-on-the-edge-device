#pragma once

#ifdef METER_TCP_TRIAL
#include "esp_http_server.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/priv/tcp_priv.h"
#include "lwip/tcpip.h"
#include "lwip/sockets.h"
#include <algorithm>
#include <cstring>

// The plain HTTP server uses this IDF 5.4 implementation. Passing nullptr
// to set_send_override does not restore it (the session would call nullptr).
extern "C" int httpd_default_send(httpd_handle_t, int, const char *, size_t, int);

namespace trial {
static_assert(TCP_SND_BUF == 8 * TCP_MSS, "Check the esp32cam-tcp sdkconfig");

constexpr int largeAssetBytes = 32 * 1024;

struct Window {
    sockaddr_in peer;
    int available;
};

// Called synchronously on the network task. Never change a PCB or keep a
// reference to it. Account for all outstanding bytes, including HTTP headers.
inline void inspectWindow(void *context)
{
    auto &window = *static_cast<Window *>(context);
    window.available = -1;
    for (auto *pcb = tcp_active_pcbs; pcb; pcb = pcb->next) {
        if (pcb->local_port == 80 && pcb->state == ESTABLISHED && IP_IS_V4(&pcb->remote_ip) &&
            pcb->remote_port == ntohs(window.peer.sin_port) &&
            ip4_addr_get_u32(ip_2_ip4(&pcb->remote_ip)) == window.peer.sin_addr.s_addr) {
            const int used = TCP_SND_BUF - tcp_sndbuf(pcb);
            window.available = std::max(0, 2 * int(TCP_MSS) - used);
            return;
        }
    }
}

inline bool ipv4Peer(int fd, Window &window)
{
    sockaddr_storage address{};
    socklen_t size = sizeof(address);
    if (getpeername(fd, reinterpret_cast<sockaddr *>(&address), &size) != 0)
        return false;
    if (address.ss_family == AF_INET) {
        memcpy(&window.peer, &address, sizeof(window.peer));
    } else if (address.ss_family == AF_INET6) {
        // The dual-stack HTTP listener may return an IPv4-mapped peer.
        sockaddr_in6 peer{};
        memcpy(&peer, &address, sizeof(peer));
        if (!IN6_IS_ADDR_V4MAPPED(&peer.sin6_addr)) return false;
        window.peer.sin_port = peer.sin6_port;
        memcpy(&window.peer.sin_addr.s_addr, &peer.sin6_addr.s6_addr[12], 4);
    } else return false;
    return true;
}

// Bound the outstanding application data to two MSS. Wait for ACKs without
// sleeping on the TCP/IP task. Fail closed if the connection disappears.
inline int limited(httpd_handle_t server, int fd, const char *buf, size_t len, int flags)
{
    Window window{};
    if (!ipv4Peer(fd, window)) return HTTPD_SOCK_ERR_FAIL;
    const int64_t deadline = esp_timer_get_time() + 5000000;
    do {
        if (tcpip_callback_wait(inspectWindow, &window) != ERR_OK || window.available < 0)
            return HTTPD_SOCK_ERR_FAIL;
        if (window.available >= int(std::min<size_t>(len, TCP_MSS)))
            return httpd_default_send(server, fd, buf, std::min(len, size_t(window.available)), flags);
        vTaskDelay(pdMS_TO_TICKS(20));
    } while (esp_timer_get_time() < deadline);
    return HTTPD_SOCK_ERR_TIMEOUT;
}

// HTTPD loops on short writes. Keep the original framing and content length.
inline int paced(httpd_handle_t server, int fd, const char *buf, size_t len, int flags)
{
    const int n = httpd_default_send(server, fd, buf, std::min<size_t>(len, TCP_MSS), flags);
    if (n >= int(TCP_MSS)) vTaskDelay(pdMS_TO_TICKS(20));
    return n;
}

class Transfer {
    httpd_handle_t server = nullptr;
    int fd = -1;
public:
    explicit Transfer(httpd_req_t *req, bool largeAsset = false) {
        const auto *query = strchr(req->uri, '?');
        httpd_send_func_t send = largeAsset ? limited : nullptr;
        const char *mode = largeAsset ? "limit" : nullptr;
        if (query) {
            const size_t pathLength = query - req->uri;
            auto matches = [&](const char *name) {
                return pathLength == strlen(name) && !memcmp(req->uri, name, pathLength);
            };
            if (largeAsset || matches("/img_tmp/alg_roi.jpg") || matches("/flow_overview.jpg")) {
                if (!strcmp(query, "?tx=wide")) { send = nullptr; mode = "wide"; }
                else if (!strcmp(query, "?tx=limit")) { send = limited; mode = "limit"; }
                else if (!strcmp(query, "?tx=pace") &&
                         (matches("/img_tmp/alg_roi.jpg") || matches("/flow_overview.jpg"))) {
                    send = paced;
                    mode = "pace";
                }
            }
        }
        if (!mode) return;
        if (send) {
            fd = httpd_req_to_sockfd(req);
            Window peer{};
            if (fd < 0 || (send == limited && !ipv4Peer(fd, peer))) return;
            if (httpd_sess_set_send_override(req->handle, fd, send) != ESP_OK) return;
            server = req->handle;
        }
        httpd_resp_set_hdr(req, "X-TX-Profile", mode);
    }

    Transfer(const Transfer &) = delete;
    Transfer &operator=(const Transfer &) = delete;
    ~Transfer() {
        if (server) httpd_sess_set_send_override(server, fd, httpd_default_send);
    }
};
}
#endif
