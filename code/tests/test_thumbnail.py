"""Compile the actual RGB downsampler and JPEG encoder on a development machine."""
from pathlib import Path
import tempfile
import subprocess

components = Path(__file__).resolve().parents[1] / "components"
cpp = (components / "jomjol_image_proc/CImageBasis.cpp").read_text()
encoder = cpp[cpp.index("struct JpegOutput"):cpp.index("ImageData* CImageBasis::writeToMemoryAsJPG")]
source = r"""
#include <cassert>
#include <vector>
#include <cstdint>
#include <cstring>
#include <cstdlib>
#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "stb_image_write.h"
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_JPEG
#include "stb_image.h"
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
bool failAllocation;
void *heap_caps_malloc(size_t size, int) {return failAllocation ? nullptr : malloc(size);}
void heap_caps_free(void *data) {free(data);}
struct ImageData { uint8_t data[128000]; size_t size=0; };
struct CImageBasis {
    uint8_t *rgb_image;
    int width, height, channels;
    bool writeThumbnail(ImageData &output);
};
""" + encoder + r"""
int main() {
    for (auto shape : {std::pair<int,int>{640,480},{480,640},{313,231},{800,600},{2,2}}) {
        std::vector<uint8_t> rgb(shape.first*shape.second*3, 113);
        const auto original = rgb;
        CImageBasis image{rgb.data(),shape.first,shape.second,3};
        ImageData out;
        assert(image.writeThumbnail(out));
        assert(rgb==original);
        int w,h,n;
        auto pixels = stbi_load_from_memory(out.data,out.size,&w,&h,&n,3);
        assert(pixels && w<=320 && h<=320 && n==3);
        if (shape.first==640) assert(w==320 && h==240);
        if (shape.first==313) assert(w==157 && h==116);
        assert(abs(int(pixels[w*h*3-1])-113) < 3);
        stbi_image_free(pixels);
        failAllocation=true;
        assert(!image.writeThumbnail(out) && out.size==0);
        failAllocation=false;
        image.channels=1;
        assert(!image.writeThumbnail(out));
    }
}
"""


def test_thumbnail():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path/'thumbnail.cpp').write_text(source)
        subprocess.run(['c++','-std=c++14','-I',str(components/'stb'),
                        'thumbnail.cpp','-o','test'],cwd=tmp,check=True)
        subprocess.run([str(path/'test')],check=True)


if __name__ == '__main__':
    test_thumbnail()
