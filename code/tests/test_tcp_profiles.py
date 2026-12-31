"""Compile the actual ESP32 send callbacks with a small fake HTTPD and TCP/IP task."""
from pathlib import Path
import tempfile
import subprocess

root = Path(__file__).resolve().parents[1]
main = root/'components/jomjol_fileserver_ota'
source = r'''
#include <cassert>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#include <sys/socket.h>
#include <netinet/in.h>
#define METER_TCP_TRIAL
#define TCP_MSS 1440
#define TCP_SND_BUF 11520
#define ERR_OK 0
#define ESP_OK 0
#define HTTPD_SOCK_ERR_TIMEOUT -3
#define HTTPD_SOCK_ERR_FAIL -1
#define pdMS_TO_TICKS(x) ((x)/10)
#define ip4_addr_get_u32(p) (*(p))
#define ip_2_ip4(p) (p)
#define IP_IS_V4(p) true
using httpd_handle_t = void *;
using httpd_send_func_t = int (*)(void *,int,const char *,size_t,int);
struct httpd_req_t { const char *uri; void *handle; };
static httpd_send_func_t callback;
static const char *mode;
static int ticks=0, error=0;
static bool ack=false, failOverride=false;
static int httpd_req_to_sockfd(httpd_req_t *) { return 12; }
static int httpd_sess_set_send_override(void *,int fd,httpd_send_func_t f) {
    assert(fd==12);
    if(failOverride) return -1;
    callback=f;
    return 0;
}
static void httpd_resp_set_hdr(httpd_req_t *,const char *key,const char *value) {
    assert(!strcmp(key,"X-TX-Profile"));
    mode=value;
}
static bool mapped=false;
static int fake_peer(int,sockaddr *addr,socklen_t *) {
    if(mapped){
        auto &v6=*reinterpret_cast<sockaddr_in6 *>(addr);
        v6.sin6_family=AF_INET6;
        v6.sin6_port=htons(74);
        v6.sin6_addr.s6_addr[10]=v6.sin6_addr.s6_addr[11]=255;
        uint32_t ip=38;
        memcpy(&v6.sin6_addr.s6_addr[12],&ip,4);
        return 0;
    }
    auto &peer=*reinterpret_cast<sockaddr_in *>(addr);
    peer.sin_family=AF_INET;
    peer.sin_port=htons(74);
    peer.sin_addr.s_addr=38;
    return 0;
}
#define getpeername fake_peer
constexpr int ESTABLISHED=1;
struct Pcb { Pcb *next; int local_port,state,remote_port; unsigned remote_ip; int free; };
static Pcb conn{nullptr,80,ESTABLISHED,74,38,TCP_SND_BUF};
static Pcb other{&conn,80,ESTABLISHED,74,39,0};
static Pcb *tcp_active_pcbs=&other;
static int tcp_sndbuf(Pcb *p){return p->free;}
static int tcpip_callback_wait(void (*fn)(void *),void *ctx){ fn(ctx); return error; }
static int64_t esp_timer_get_time(){return ticks*10000LL;}
static void vTaskDelay(int n){ticks+=n; if(ack)conn.free=TCP_SND_BUF;}
#include "TransferTrial.h"
static std::string output;
extern "C" int httpd_default_send(void *,int,const char *buf,size_t len,int) {
    output.append(buf,len);
    return int(len);
}
int main(){
    int server;
    httpd_req_t req{nullptr,&server};
    callback=httpd_default_send;
    for(const char *url:{"/img_tmp/alg_roi.jpg","/img_tmp/alg_roi.jpg?timestamp=10",
        "/flow_overview.jpg?tx=bad","/upload/data?tx=limit","/img_tmp/alg_roi.jpg?tx=pace&extra=1"}) {
        req.uri=url; trial::Transfer t(&req); assert(callback==httpd_default_send && !mode);
    }
    static_assert(trial::largeAssetBytes==32768);
    for(const char *url:{"/trainer.html","/trainer.html?v=1","/plotly.js?cache=foo"}) {
        req.uri=url;
        { trial::Transfer t(&req,true); assert(callback==trial::limited && !strcmp(mode,"limit")); }
        assert(callback==httpd_default_send);
    }
    req.uri="/trainer.html?tx=wide";
    { trial::Transfer t(&req,true); assert(callback==httpd_default_send && !strcmp(mode,"wide")); }
    req.uri="/flow_overview.jpg?tx=wide";
    { trial::Transfer t(&req); assert(callback==httpd_default_send && !strcmp(mode,"wide")); }
    req.uri="/img_tmp/alg_roi.jpg?tx=pace";
    {
        trial::Transfer t(&req);
        assert(callback==trial::paced && !strcmp(mode,"pace"));
        std::string payload(38985,'x');
        size_t used=0;
        while(used<payload.size()){
            int n=callback(&server,12,payload.data()+used,payload.size()-used,0);
            assert(n>0 && n<=TCP_MSS); used+=n;
        }
        assert(output==payload && ticks==54);
    }
    assert(callback==httpd_default_send);
    req.uri="/flow_overview.jpg?tx=limit";
    {
        trial::Transfer t(&req);
        assert(callback==trial::limited && !strcmp(mode,"limit"));
        std::string payload(4096,'a');
        auto send=[&](){return callback(&server,12,payload.data(),payload.size(),0);};
        assert(send()==2880);
        mapped=true;
        assert(send()==2880);
        conn.free=TCP_SND_BUF-1440;
        assert(send()==1440);
        conn.free=TCP_SND_BUF-2880;
        assert(send()==HTTPD_SOCK_ERR_TIMEOUT);
        ack=true;
        assert(send()==2880);
        conn.state=0;
        assert(send()==HTTPD_SOCK_ERR_FAIL);
        conn.state=ESTABLISHED;
        error=-1;
        assert(send()==HTTPD_SOCK_ERR_FAIL);
    }
    assert(callback==httpd_default_send);
    mode=nullptr; failOverride=true;
    { trial::Transfer t(&req); assert(callback==httpd_default_send && !mode); }
}
'''
with tempfile.TemporaryDirectory() as temp:
    d=Path(temp)
    for header in ['esp_http_server.h','esp_timer.h','freertos/FreeRTOS.h','freertos/task.h',
                   'lwip/priv/tcp_priv.h','lwip/tcpip.h','lwip/sockets.h']:
        (d/header).parent.mkdir(exist_ok=True,parents=True)
        (d/header).touch()
    (d/'check.cpp').write_text(source)
    subprocess.run(['c++','-std=c++17','-Wall','-Werror','-I',str(d),'-I',str(main),
                    str(d/'check.cpp'),'-o',str(d/'check')],check=True)
    subprocess.run([str(d/'check')],check=True)
    print('Pass: request scope, short writes, delay, two-segment cap, ACKs, timeout, failure and restoration')
