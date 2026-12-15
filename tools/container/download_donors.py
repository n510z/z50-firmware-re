import concurrent.futures, hashlib, json, re, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def download(model):
    page = ROOT / (model + '-download.html')
    html = page.read_text(encoding='utf-8-sig')
    url = re.search(r'href="(https://crossgate[^\"]+)"', html).group(1).replace('&amp;', '&')
    name = re.search(r'\bZ[\w]+\.bin', html).group(0)
    target = ROOT / name
    with urllib.request.urlopen(url, timeout=90) as response:
        final_url = response.url
        size = response.headers.get('Content-Length')
        with target.with_suffix('.part').open('wb') as out:
            while chunk := response.read(1024 * 1024):
                out.write(chunk)
    part = target.with_suffix('.part')
    if size and part.stat().st_size != int(size):
        raise ValueError('Incomplete download')
    part.rename(target)
    result = dict(model=model, file=name, url=final_url, bytes=target.stat().st_size,
                  sha256=hashlib.sha256(target.read_bytes()).hexdigest())
    (ROOT / (model + '-download.json')).write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result), flush=True)

if __name__ == '__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(download, ['Z50II', 'Z8', 'Z9']))
