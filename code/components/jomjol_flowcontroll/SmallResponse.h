#pragma once

#include "esp_http_server.h"
#include <cstdio>
#include <cstring>
#include <string>

namespace meter {

// Only for complete 200 responses with the fixed API headers below. httpd_send
// uses the session transport but does not serialize headers set by the caller.
enum class Type { Html, Json, Plain };

inline esp_err_t sendSmall(httpd_req_t *req, Type type, const std::string &body)
{
    const char *mime = type == Type::Json ? HTTPD_TYPE_JSON :
                       type == Type::Plain ? "text/plain" : HTTPD_TYPE_TEXT;
    // Fit a normal response into one TCP MSS on esp32cam-tcp. No shared buffer
    // or session override to clean up on a keep-alive connection.
    char packet[1440];
    bool combine = body.size() < sizeof(packet);
#ifdef METER_TCP_TRIAL
    const char *query = std::strchr(req->uri, '?');
    if (query && !std::strcmp(query, "?tx=split")) combine = false;
#endif
    if (combine) {
        const int n = std::snprintf(packet, sizeof(packet),
            "HTTP/1.1 200 OK\r\nContent-Type: %s\r\nContent-Length: %u\r\n"
            "Access-Control-Allow-Origin: *\r\n\r\n", mime, unsigned(body.size()));
        if (n > 0 && size_t(n) + body.size() <= sizeof(packet)) {
            std::memcpy(packet + n, body.data(), body.size());
            const size_t total = size_t(n) + body.size();
            size_t sent = 0;
            while (sent < total) {
                const int written = httpd_send(req, packet + sent, total - sent);
                // Abort on a broken connection. Never send a second header.
                if (written <= 0) return ESP_FAIL;
                sent += written;
            }
            return ESP_OK;
        }
    }

    if (httpd_resp_set_type(req, mime) != ESP_OK ||
        httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*") != ESP_OK)
        return ESP_FAIL;
    return httpd_resp_send(req, body.data(), body.size());
}

} // namespace meter
