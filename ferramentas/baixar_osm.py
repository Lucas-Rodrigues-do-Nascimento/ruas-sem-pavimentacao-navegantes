"""Baixa do OpenStreetMap a base cartográfica de Navegantes para ferramentas/cache/.
Só precisa rodar de novo quando quiser atualizar o mapa-base (ruas novas etc.)."""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from osm import run
C = os.path.join(os.path.dirname(__file__), 'cache')
AREA = 'area["name"="Navegantes"]["admin_level"="8"]["boundary"="administrative"]->.a;'
Q = {
 'limites': f'[out:json][timeout:180];relation(296609);out geom;{AREA}relation(area.a)["boundary"="administrative"]["admin_level"="10"];out geom;',
 'vizinhos': '[out:json][timeout:180];relation(296609);<;>;relation(around:3000,-26.83,-48.70)["boundary"="administrative"]["admin_level"="8"];out tags center;',
 'vias_fora': '[out:json][timeout:300];way(-26.97,-48.86,-26.70,-48.55)["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"];out geom tags;',
 'agua': '[out:json][timeout:300];(relation(-26.97,-48.86,-26.70,-48.55)["natural"="water"];way(-26.97,-48.86,-26.70,-48.55)["natural"="water"];way(-26.97,-48.86,-26.70,-48.55)["waterway"~"^(river|canal|stream)$"];way(-27.05,-48.95,-26.60,-48.45)["natural"="coastline"];way(-26.97,-48.86,-26.70,-48.55)["aeroway"="runway"];);out geom tags;',
 'pontos': f'[out:json][timeout:180];{AREA}(nwr(area.a)["amenity"~"^(hospital|townhall|school|clinic|library|fire_station|police)$"];nwr(area.a)["aeroway"="terminal"];nwr(area.a)["amenity"="ferry_terminal"];);out center tags;',
}
# vias em blocos (a consulta única sobrecarrega o servidor)
lats = [-26.925, -26.87, -26.82, -26.73]; lons = [-48.835, -48.74, -48.68, -48.64, -48.605]
for i in range(len(lats) - 1):
    for j in range(len(lons) - 1):
        Q[f'vias_{i}{j}'] = f'[out:json][timeout:180];way({lats[i]},{lons[j]},{lats[i+1]},{lons[j+1]})["highway"];out geom tags;'
for k, q in Q.items():
    if os.path.exists(os.path.join(C, k + '.json')) and '--forcar' not in sys.argv: print(k, 'já em cache'); continue
    print('baixando', k, '...'); d = run(q)
    json.dump(d, open(os.path.join(C, k + '.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    print('  ', len(d['elements']), 'elementos')
