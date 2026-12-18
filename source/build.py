"""Package the Christmas card as one offline-capable HTML file.

python3 source/build.py /path/to/encoded-assets
The input directory contains WebP renders, the WOFF2 title font, the MP3 and
village-layout.json. See the README for the render and encode commands.
"""

from base64 import b64encode
import json
from pathlib import Path
import sys

source = Path(__file__).resolve().parent
assets = Path(sys.argv[1])


def data_url(filename, mime):
    return f'data:{mime};base64,' + b64encode((assets / filename).read_bytes()).decode('ascii')


layout = json.loads((assets / 'village-layout.json').read_text())
script = (source / 'card.js').read_text().replace('/* Artwork layout */ {}', json.dumps(layout, separators=(',', ':')))
script = script.replace('@@FROST@@', data_url('village-frost.webp', 'image/webp'))
script = script.replace('@@MUSIC@@', data_url('score.mp3', 'audio/mpeg'))
html = (source / 'card.html').read_text()
for slot, filename, mime in (
    ('TITLE', 'Title.woff2', 'font/woff2'),
    ('BOX', 'box.webp', 'image/webp'),
    ('LID', 'lid.webp', 'image/webp'),
    ('VILLAGE', 'village.webp', 'image/webp'),
    ('RABBIT', 'rabbit.webp', 'image/webp'),
):
    html = html.replace(f'@@{slot}@@', data_url(filename, mime))
html = html.replace('@@SCRIPT@@', script.strip())
assert '@@' not in html
(target := source.parent / 'index.html').write_text(html)
print(f'{target} ({target.stat().st_size:,} bytes)')
