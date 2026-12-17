"""Populate the optional local Blades library without replacing existing files."""
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urljoin

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
BASE = 'https://pichenettes.github.io/mutable-instruments-documentation/modules/blades/'
PDFS = {
    'docs/blades_v40.pdf': BASE + 'downloads/blades_v40.pdf',
    'docs/blades_quickstart.pdf': BASE + 'downloads/blades_quickstart.pdf',
    'datasheets/v2164.pdf': 'https://electricdruid.net/wp-content/uploads/2015/07/V2164.pdf',
    'datasheets/opa167x.pdf': 'https://www.ti.com/lit/ds/symlink/opa1679.pdf',
    'datasheets/tl074.pdf': 'https://www.ti.com/lit/ds/symlink/tl074.pdf',
    'datasheets/lm4040.pdf': 'https://www.ti.com/lit/ds/symlink/lm4040.pdf',
}


def download(url):
    print(url, flush=True)
    return subprocess.check_output(['curl', '-fsSL', '--retry', '2', '--max-time', '90', url])


def save(path, url):
    if path.exists():
        return
    data = download(url)
    signature = {'.pdf': b'%PDF-', '.png': b'\x89PNG', '.jpg': b'\xff\xd8'}
    if not data.startswith(signature[path.suffix]):
        raise ValueError(f'Unexpected file type from {url}')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def offline_page(name):
    url = BASE if name == 'index' else BASE + name + '/'
    body = BeautifulSoup(download(url), 'html.parser').select_one('[itemprop=articleBody]')
    if body is None:
        raise ValueError(f'Article missing from {url}')
    for image in body.select('img[src]'):
        src = urljoin(url, image['src'])
        if not src.startswith(BASE + 'images/'):
            raise ValueError(f'Unexpected image URL {src}')
        image['src'] = src[len(BASE):]
        save(ROOT / 'docs' / image['src'], src)
    for link in body.select('a[href]'):
        if not link['href'].startswith('#'):
            href = urljoin(url, link['href'])
            link['href'] = href.removeprefix(BASE + 'downloads/')
    page = ROOT / 'docs' / (name + '.html')
    if not page.exists():
        page.write_text(f"""<!doctype html><meta charset="utf-8">
<title>Blades | {name}</title>
<style>body{{margin:2em auto;max-width:48em;padding:0 1em;font:17px/1.5 sans-serif}}
img{{max-width:100%;display:block;margin:auto}}td{{padding:0 1em}}h2,h3{{break-after:avoid}}</style>
<h1>Mutable Instruments Blades</h1>{body}""", encoding='utf-8')


def main():
    hardware = ROOT.parent / 'eurorack/blades/hardware_design'
    if not (hardware / 'Blades.xlsx').is_file():
        raise SystemExit('Run git submodule update --init eurorack from the repository root.')
    for source in hardware.rglob('*'):
        target = ROOT / 'hardware_design' / source.relative_to(hardware)
        if source.is_file() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    for filename, url in PDFS.items():
        save(ROOT / filename, url)
    for name in ('index', 'manual', 'original_blurb'):
        offline_page(name)


if __name__ == '__main__':
    main()
