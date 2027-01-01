"""Exercise the firmware sender with an HTTPD stub, both with and without trial controls."""
from pathlib import Path
import subprocess
import tempfile

flow = Path(__file__).resolve().parents[1] / "components" / "jomjol_flowcontroll"
source = r'''
#include <cassert>
#include <string>
#include <algorithm>
using esp_err_t = int;
constexpr int ESP_OK=0, ESP_FAIL=-1;
#define HTTPD_TYPE_JSON "application/json"
#define HTTPD_TYPE_TEXT "text/html"
struct httpd_req_t { const char *uri; };
std::string wire, type;
int writes, fallback, limit=2000, stop=-1, error=-1;
int httpd_send(httpd_req_t*, const char *p, size_t n) {
    if (writes++ == stop) return error;
    int accepted=std::min(int(n), limit);
    wire.append(p, accepted);
    return accepted;
}
int httpd_resp_set_type(httpd_req_t*,const char *mime) { type=mime; return ESP_OK; }
int httpd_resp_set_hdr(httpd_req_t*,const char *k,const char *v) {
    assert(std::string(k)=="Access-Control-Allow-Origin" && std::string(v)=="*");
    return ESP_OK;
}
int httpd_resp_send(httpd_req_t*,const char *p,size_t n) {
    ++fallback;
    wire.assign(p,n);
    return ESP_OK;
}
#include "SmallResponse.h"
using namespace meter;
int main() {
    httpd_req_t req{"/json"};
    auto check=[&](Type t,const std::string &mime,const std::string &body,bool split=false) {
        wire.clear(); type.clear(); writes=fallback=0;
        std::string expected="HTTP/1.1 200 OK\r\nContent-Type: "+mime+"\r\nContent-Length: "+
            std::to_string(body.size())+"\r\nAccess-Control-Allow-Origin: *\r\n\r\n"+body;
        assert(sendSmall(&req,t,body)==ESP_OK);
        if(split || expected.size()>1440) {
            assert(fallback==1 && writes==0 && wire==body && type==mime);
        } else {
            assert(fallback==0 && wire==expected && writes==int((expected.size()+limit-1)/limit));
        }
    };
    check(Type::Html,"text/html","");
    check(Type::Plain,"text/plain","°C");
    check(Type::Json,"application/json",std::string("abc\0xyz",7));
    for (size_t n=1300;n<1450;++n) check(Type::Json,"application/json",std::string(n,'x'));
    limit=11;
    check(Type::Json,"application/json","{}");
    stop=1;
    for(int rc : {0,-1,-3}) {
        writes=0; wire.clear(); error=rc;
        assert(sendSmall(&req,Type::Html,"date")==ESP_FAIL);
        assert(wire.size()==11 && fallback==0);
    }
    limit=2000; stop=-1;
    req.uri="/json?tx=split";
#ifdef METER_TCP_TRIAL
    check(Type::Json,"application/json","{}",true);
#else
    check(Type::Json,"application/json","{}");
#endif
    req.uri="/json";
    check(Type::Json,"application/json","{}");
}
'''


def test_small_response():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "esp_http_server.h").touch()
        (root / "small.cpp").write_text(source)
        for flags in ([], ["-DMETER_TCP_TRIAL"]):
            subprocess.run(["c++", "-std=c++14", "-Wall", "-Wextra", "-Werror", *flags,
                            "-I", folder, "-I", str(flow), "small.cpp", "-o", "test"],
                           cwd=root, check=True)
            subprocess.run([str(root / "test")], check=True)


if __name__ == "__main__":
    test_small_response()
