# Print the download URL of the Ghidra 12.2 PUBLIC release (falls back to the newest 12.x).
import json
import urllib.request

req = urllib.request.Request('https://api.github.com/repos/NationalSecurityAgency/ghidra/releases?per_page=20',
                             headers={'User-Agent': 'z50-ghidra-setup'})
releases = json.load(urllib.request.urlopen(req, timeout=60))
assets = [(r['tag_name'], a['browser_download_url']) for r in releases for a in r['assets']
          if a['name'].endswith('.zip') and 'PUBLIC' in a['name']]
pick = [u for t, u in assets if '12.2' in t] or [u for t, u in assets if '_12.' in t] or [assets[0][1]]
print(pick[0])
