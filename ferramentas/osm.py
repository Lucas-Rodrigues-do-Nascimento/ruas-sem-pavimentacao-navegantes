"""Consulta à Overpass API (OpenStreetMap) com novas tentativas."""
import sys, json, time, urllib.request, urllib.parse
SERVERS = ["https://overpass-api.de/api/interpreter", "https://lz4.overpass-api.de/api/interpreter", "https://z.overpass-api.de/api/interpreter"]
def run(q, tries=12):
    for i in range(tries):
        url = SERVERS[i % len(SERVERS)]
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode({'data': q}).encode(), headers={'User-Agent': 'mapa-ruas-navegantes/1.0'})
            return json.loads(urllib.request.urlopen(req, timeout=300).read().decode('utf-8'))
        except Exception as e:
            print('  tentativa', i + 1, 'falhou:', str(e)[:80], file=sys.stderr); time.sleep(min(60, 10 + 5 * i))
    raise SystemExit('Overpass indisponível; tente mais tarde.')
