"""Bundle the normal landing page in a staged (uncompressed) Web UI directory."""
from pathlib import Path
import argparse
import json
import re


def bundle(folder):
    index = folder / 'index.html'
    html = index.read_text(encoding='utf-8')

    def replace_one(pattern, content):
        nonlocal html
        html, count = re.subn(pattern, lambda _: content, html)
        if count != 1:
            raise ValueError(f'Expected one index entry for {pattern}')

    for name in ('style.css', 'firework.css'):
        css = (folder / name).read_text(encoding='utf-8')
        replace_one(r'<link [^>]*href="' + re.escape(name) + r'\?v=[^"]+"[^>]*>', '<style>' + css + '</style>')
    common = (folder / 'common.js').read_text(encoding='utf-8')
    if '</script' in common.lower():
        raise ValueError('Embedded script contains a closing script tag')
    replace_one(r'<script [^>]*src="common\.js\?v=[^"]+"></script>', '<script>' + common + '</script>')

    # Keep one source for the iframe and the standalone page. Escape HTML in
    # script data, especially the nested </script> element and HTML comments.
    page = (folder / 'overview.html').read_text(encoding='utf-8')
    payload = json.dumps(page, ensure_ascii=False).replace('<', r'\u003c')
    replace_one(r'const embeddedOverview = null;', 'const embeddedOverview = ' + payload + ';')
    index.write_text(html, encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    bundle(parser.parse_args().folder)
