"""
Gera os dados do mapa a partir das planilhas.

  python ferramentas/gerar.py            -> lê planilhas/*.xlsx e grava mapa/dados/trechos.js
  python ferramentas/gerar.py --base     -> também refaz o mapa-base (mapa/dados/base.js)

Cada planilha: título na linha 1 contendo "BAIRRO <NOME>" (e opcionalmente "REV. dd/mm/aa"),
cabeçalho na linha 2 e, a partir da linha 3: ID | Via | Nº ref. A | Nº ref. B | Extensão (m).
Referências aceitas: "Início", "ao Fim"/"Até o final", "Esquina com <rua>", "nº 123",
"LAT: -26.89, LON: -48.64". Correções manuais ficam em ferramentas/ajustes.json.
"""
import glob, itertools, json, math, os, re, sys, unicodedata, difflib, datetime
import networkx as nx
import openpyxl
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import linemerge, polygonize, unary_union, substring, nearest_points, split

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(RAIZ, 'ferramentas', 'cache')
SAIDA = os.path.join(RAIZ, 'mapa', 'dados')
AJUSTES = os.path.join(RAIZ, 'ferramentas', 'ajustes.json')

# ---------------------------------------------------------------- projeção local (metros)
LAT0 = -26.85
KX = 111320 * math.cos(math.radians(LAT0)); KY = 110540
def P(lat, lon): return (lon * KX, lat * KY)
def LL(x, y, n=6): return [round(y / KY, n), round(x / KX, n)]

def sem_acento(s): return unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
def slug(s): return re.sub(r'[^a-z0-9]+', '-', sem_acento(s)).strip('-')
GENERICAS = r'\b(trecho|da|de|do|das|dos|a|o|e|rua|r|avenida|av|servidao|serv|beco|travessa|tv|vereador|ver|doutor|dr|padre|pe|desportista|jornalista|prefeito|professora?|prof|profa|radial|deputado|dep|governador|gov|coronel|cel|capitao|cap|comandante|cmte|senador|sen|engenheiro|eng|irma|frei|dom|santa|sao|jr|junior|filho|neto)\b\.?'
def chave(s): return ' '.join(re.sub(r'[^a-z ]', ' ', re.sub(GENERICAS, ' ', sem_acento(s))).split())

def carregar(nome):
    return json.load(open(os.path.join(CACHE, nome + '.json'), encoding='utf-8'))['elements']

# ---------------------------------------------------------------- dados OSM
def poligono_rel(e):
    outer = [LineString([P(g['lat'], g['lon']) for g in m['geometry']]) for m in e.get('members', []) if m.get('geometry') and m['role'] in ('outer', '')]
    inner = [LineString([P(g['lat'], g['lon']) for g in m['geometry']]) for m in e.get('members', []) if m.get('geometry') and m['role'] == 'inner']
    pol = unary_union(list(polygonize(unary_union(outer))))
    if inner: pol = pol.difference(unary_union(list(polygonize(unary_union(inner)))))
    return pol.buffer(0)

lim = carregar('limites')
MUNI = next(poligono_rel(e) for e in lim if e['id'] == 296609)
BAIRROS = {}
for e in lim:
    if e['tags'].get('admin_level') == '10':
        n = e['tags']['name']
        BAIRROS[slug(n)] = {'nome': n, 'geo': poligono_rel(e)}

vias, vistos = [], set()
for f in sorted(glob.glob(os.path.join(CACHE, 'vias_*.json'))) + [os.path.join(CACHE, 'vias_fora.json')]:
    for e in json.load(open(f, encoding='utf-8'))['elements']:
        if e['type'] != 'way' or e['id'] in vistos or 'geometry' not in e: continue
        vistos.add(e['id'])
        e['ls'] = LineString([P(g['lat'], g['lon']) for g in e['geometry']])
        e['nome'] = e['tags'].get('name', '')
        e['k'] = chave(e['nome']) if e['nome'] else ''
        e['dentro'] = MUNI.buffer(30).intersects(e['ls'])
        vias.append(e)
VEICULAR = lambda w: w['tags']['highway'] not in ('footway', 'path', 'steps', 'cycleway', 'bridleway', 'corridor', 'proposed', 'construction', 'platform', 'elevator')

# ---------------------------------------------------------------- localização de ruas
def nota_nome(q, k):
    if not q or not k: return 0
    r = difflib.SequenceMatcher(None, q, k).ratio()
    a, b = set(q.split()), set(k.split())
    if len(b) >= 2 and b <= a or len(a) >= 2 and a <= b: r = max(r, 0.9)
    return r

def achar_rua(nome, zona, buf=250, minimo=0.86):
    """vias com o nome mais parecido dentro da zona (bairro + margem)."""
    z = zona.buffer(buf); q = chave(nome)
    cand = {}
    for w in vias:
        if not w['k'] or not w['dentro'] or not VEICULAR(w) or not w['ls'].intersects(z): continue
        cand.setdefault(w['nome'], []).append(w)
    if not cand: return None, []
    melhor = max(cand, key=lambda n: (nota_nome(q, chave(n)), -len(n)))
    if nota_nome(q, chave(melhor)) < minimo: return None, []
    return melhor, cand[melhor]

def grafo(ws):
    G = nx.Graph()
    for w in ws:
        c = list(w['ls'].coords)
        for a, b in zip(c, c[1:]): G.add_edge(a, b, weight=math.dist(a, b))
    while nx.number_connected_components(G) > 1:   # liga pedaços separados por falha de mapeamento
        comps = list(nx.connected_components(G))
        pontas = lambda c: [n for n in c if G.degree(n) == 1] or list(c)
        d, a, b = min((math.dist(a, b), a, b) for a in pontas(comps[0]) for c in comps[1:] for b in pontas(c))
        if d > 90: break
        G.add_edge(a, b, weight=d)
    return G

def encaixar(G, pt):
    melhor = None
    for a, b in G.edges():
        seg = LineString([a, b]); d = seg.distance(Point(pt))
        if melhor is None or d < melhor[0]: melhor = (d, a, b, seg)
    d, a, b, seg = melhor
    q = seg.interpolate(seg.project(Point(pt))).coords[0]
    if q not in G:
        G.remove_edge(a, b); G.add_edge(a, q, weight=math.dist(a, q)); G.add_edge(q, b, weight=math.dist(q, b))
    return q, d

def esquinas(G, ws, transversal, zona):
    nome, cw = achar_rua(transversal, zona, 500)
    rod = re.search(r'\b(br|sc)\s*-?\s*(\d{3})', sem_acento(transversal))
    if rod:   # rodovia: inclui as vias com esse número no nome ou no código (ref)
        alvo = f'{rod.group(1)}-{rod.group(2)}'.upper(); z = zona.buffer(500)
        extra = [w for w in vias if VEICULAR(w) and w['ls'].intersects(z) and (alvo in w['tags'].get('ref', '').upper().replace(' ', '-') or alvo in w['nome'].upper().replace(' ', '-'))]
        cw = list({id(w): w for w in cw + extra}.values()); nome = nome or alvo
    if not cw: return None, []
    cl = unary_union([w['ls'] for w in cw])
    nos = [n for n in G.nodes if cl.distance(Point(n)) < 0.5]
    if nos: return nome, nos
    p, _ = nearest_points(unary_union([w['ls'] for w in ws]), cl)
    if p.distance(cl) > 60: return nome, []
    return nome, [encaixar(G, p.coords[0])[0]]

def pontas(G, ws, so_sem_saida=True):
    L = [n for n in G.nodes if G.degree(n) == 1]
    if not so_sem_saida: return L
    nomes = {id(w) for w in ws}
    sem_saida = [n for n in L if not any(id(w) not in nomes and VEICULAR(w) and w['tags']['highway'] != 'service' and w['ls'].distance(Point(n)) < 0.5 for w in vias)]
    return sem_saida or L

def dist(G, a, b): return nx.shortest_path_length(G, a, b, weight='weight') if nx.has_path(G, a, b) else 1e9
def caminho(G, a, b):
    p = nx.shortest_path(G, a, b, weight='weight')
    return LineString(p if len(p) > 1 else [p[0], p[0]])
def andar(G, a, L, rumo):
    linha = caminho(G, a, rumo)
    return linha if linha.length <= L else substring(linha, 0, L)

# ---------------------------------------------------------------- interpretação das referências
def ler_ref(r):
    s = str(r or '').strip(); t = sem_acento(s)
    m = re.search(r'lat[^\d-]*(-?\d+[.,]\d+)[^\d-]+lon[^\d-]*(-?\d+[.,]\d+)', t)
    if m: return ('pt', float(m.group(1).replace(',', '.')), float(m.group(2).replace(',', '.')))
    if re.match(r'^(d[oe]\s+)?(inicio|comeco)', t): return ('ini',)
    if re.search(r'\b(fim|final)\b', t): return ('fim',)
    m = re.search(r'(?:esquina|esq\.?|cruzamento)\s*(?:com)?\s*(?:a\s+)?(.+)', s, flags=re.I)
    if m: return ('x', m.group(1).strip())
    m = re.search(r'n[º°o.]?\s*(\d+)', t)
    if m: return ('n', m.group(1))
    if re.search(r'[a-z]{3}', t): return ('x', s)   # só o nome de uma via: tratado como cruzamento
    return ('?', s)

def texto_ref(ref, nome_oficial=None):
    k = ref[0]
    if k == 'ini': return 'Início da rua'
    if k == 'fim': return 'fim da rua'
    if k == 'x': return nome_oficial or ref[1]
    if k == 'n': return 'Nº ' + ref[1]
    if k == 'pt': return nome_oficial[0].upper() + nome_oficial[1:] if nome_oficial else 'coordenada da planilha'
    return ref[1]

def _resolver(ws, zona, A, B, L, soltos_out):
    """devolve (linha, traçado, nota, nomes oficiais das transversais)"""
    G = grafo(ws); nomes = {}; soltos = soltos_out
    def fixos(ref, lado):
        if ref[0] == 'pt':   # coordenada: encaixa na rua; se estiver além do fim mapeado, prolonga até ela
            n, d = encaixar(G, P(ref[1], ref[2]))
            if d > 300: return []
            if d > 6: soltos.append(P(ref[1], ref[2]))
            return [n]
        if ref[0] == 'x':
            nome, nos = esquinas(G, ws, ref[1], zona); nomes[lado] = nome; return nos
        return None
    fa, fb = fixos(A, 'a'), fixos(B, 'b')
    if fa == [] or fb == []:
        falta = A[1] if fa == [] else B[1]
        return None, 'sem_local', f'Não encontrei o cruzamento com "{falta}" no mapa.', nomes
    def melhor_par(X, Y):
        return min(((abs(dist(G, x, y) - L), x, y) for x in X for y in Y if x != y or soltos), key=lambda t: t[0])[1:]
    livre = lambda r: r[0] in ('ini', 'fim')
    if fa and fb:
        return caminho(G, *melhor_par(fa, fb)), 'osm', None, nomes
    if (fa or fb) and (livre(A) or livre(B)):
        return caminho(G, *melhor_par(fa or fb, pontas(G, ws))), 'osm', None, nomes
    if livre(A) and livre(B):
        lv = pontas(G, ws, False)
        if len(lv) < 2: lv = list(G.nodes)
        return caminho(G, *melhor_par(lv, lv)), 'osm', None, nomes
    if (fa or fb) and 'n' in (A[0], B[0]):
        a = (fa or fb)
        opcoes = [(abs(min(dist(G, x, p), L) - L), -dist(G, x, p), x, p) for x in a for p in pontas(G, ws, False)]
        _, _, x, p = min(opcoes)
        return andar(G, x, L, p), 'aproximado', 'O número de referência não está no mapa: o trecho foi medido a partir da esquina; confira o sentido.', nomes
    if 'n' in (A[0], B[0]) and (livre(A) or livre(B)):
        lv = pontas(G, ws)
        fim = max(lv, key=lambda n: max(dist(G, n, m) for m in G.nodes if dist(G, n, m) < 1e9))
        outro = max(G.nodes, key=lambda m: dist(G, fim, m) if dist(G, fim, m) < 1e9 else -1)
        return andar(G, fim, L, outro), 'aproximado', 'O número de referência não está no mapa: o trecho foi medido a partir da ponta sem saída.', nomes
    lv = pontas(G, ws, False)
    linha = max((caminho(G, x, y) for x, y in itertools.combinations(lv, 2)), key=lambda l: l.length) if len(lv) > 1 else LineString(list(G.nodes)[:2])
    m = linha.length / 2
    return substring(linha, max(0, m - L / 2), min(linha.length, m + L / 2)), 'aproximado', 'Os números de referência não estão no mapa: o trecho foi centrado na rua.', nomes

def resolver(ws, zona, A, B, L):
    soltos = []
    linha, tracado, nota, nomes = _resolver(ws, zona, A, B, L, soltos)
    if linha is not None and soltos:
        c = list(linha.coords)
        for q in soltos:
            if math.dist(q, c[0]) < math.dist(q, c[-1]): c.insert(0, q)
            else: c.append(q)
        c = [x for i, x in enumerate(c) if i == 0 or x != c[i - 1]]
        linha = LineString(c)
        if tracado == 'osm' and linha.length > 0:
            nota = nota or 'Parte do trecho vai além do que está mapeado no OpenStreetMap: ligado em linha reta até a coordenada da planilha.'
    return linha, tracado, nota, nomes

# ---------------------------------------------------------------- planilhas
def identificar_bairro(titulo, arquivo):
    alvo = ''
    m = re.search(r'bairro\s+(.+?)(?:\s+-|\s+–|$)', sem_acento(titulo or ''))
    if m: alvo = m.group(1)
    for tentativa in (alvo, sem_acento(os.path.splitext(os.path.basename(arquivo))[0])):
        if not tentativa: continue
        k = max(BAIRROS, key=lambda b: difflib.SequenceMatcher(None, slug(tentativa), b).ratio())
        if difflib.SequenceMatcher(None, slug(tentativa), k).ratio() > 0.75: return k
    return None

def ler_planilha(arq):
    ws = openpyxl.load_workbook(arq, data_only=True).active
    titulo = str(ws['A1'].value or '')
    linhas = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if not r or not isinstance(r[0], (int, float)) or not r[1]: continue
        try: ext = float(r[4] or 0)
        except (TypeError, ValueError): ext = 0
        linhas.append({'id': int(r[0]), 'via': str(r[1]).strip(), 'a': r[2], 'b': r[3], 'ext': round(ext)})
    rev = re.search(r'REV\.?\s*([\d/.-]+)', titulo, flags=re.I)
    return titulo, (rev.group(1) if rev else ''), linhas

def chave_ajuste(bairro, via, a, b): return '|'.join([bairro, chave(via), sem_acento(str(a or '')).strip(), sem_acento(str(b or '')).strip()])

def nome_exibicao(via, oficial):
    if oficial: return oficial
    n = re.sub(r'^trecho\s+(da\s+|do\s+)?', '', via.strip(), flags=re.I)
    n = n[0].upper() + n[1:]
    if not re.match(r'(rua|beco|servid|av|travessa|estrada|rodovia)', sem_acento(n)): n = 'Rua ' + n
    return n

def processar():
    ajustes = json.load(open(AJUSTES, encoding='utf-8')) if os.path.exists(AJUSTES) else {}
    usados = set()
    saida = {}
    arquivos = [f for f in sorted(glob.glob(os.path.join(RAIZ, 'planilhas', '*.xlsx'))) if not os.path.basename(f).startswith(('~$', 'MODELO'))]
    for arq in arquivos:
        titulo, rev, linhas = ler_planilha(arq)
        bk = identificar_bairro(titulo, arq)
        if not bk:
            print(f'!! {os.path.basename(arq)}: bairro não reconhecido no título "{titulo}" — planilha ignorada'); continue
        zona = BAIRROS[bk]['geo']
        print(f'\n== {BAIRROS[bk]["nome"]} ({os.path.basename(arq)}) — {len(linhas)} trechos')
        trechos = []
        for r in linhas:
            A, B = ler_ref(r['a']), ler_ref(r['b'])
            oficial, ws = achar_rua(r['via'], zona)
            linha, tracado, nota, nomes = None, 'sem_local', None, {}
            aj = ajustes.get(chave_ajuste(bk, r['via'], r['a'], r['b']))
            if aj:
                usados.add(chave_ajuste(bk, r['via'], r['a'], r['b']))
                linha = LineString([P(*c) for c in aj['coords']]) if aj.get('coords') else None
                tracado = aj.get('tracado', 'ajuste'); nota = aj.get('nota')
                if aj.get('nome'): oficial = aj['nome']
                for lado, ref in (('a', A), ('b', B)):
                    if ref[0] == 'x': nomes[lado] = achar_rua(ref[1], zona, 500)[0]
            elif ws:
                try: linha, tracado, nota, nomes = resolver(ws, zona, A, B, r['ext'])
                except Exception as ex: nota = 'Erro ao traçar: ' + str(ex)[:80]
                if (linha is None or linha.length < 1) and A[0] == 'pt' and B[0] == 'pt':
                    linha = LineString([P(A[1], A[2]), P(B[1], B[2])]); tracado = 'estimado'
                    nota = 'A rua está incompleta no OpenStreetMap: traçado em linha reta entre as coordenadas da planilha.'
                elif A[0] == 'pt' and B[0] == 'pt' and r['ext']:
                    reta = LineString([P(A[1], A[2]), P(B[1], B[2])])
                    if linha.length > max(1.5 * r['ext'], r['ext'] + 30) and abs(reta.length - r['ext']) < abs(linha.length - r['ext']):
                        linha = reta; tracado = 'estimado'   # o caminho pelo mapa dá a volta: a linha reta bate com a extensão
                        nota = 'O caminho pelo OpenStreetMap não corresponde à extensão da planilha: traçado em linha reta entre as coordenadas.'
            elif A[0] == 'pt' and B[0] == 'pt':
                linha = LineString([P(A[1], A[2]), P(B[1], B[2])]); tracado = 'estimado'
                nota = 'Via não está no OpenStreetMap: traçado em linha reta entre as coordenadas da planilha.'
            else:
                nota = 'Não foi possível localizar esta via no mapa. Informe a localização (coordenadas) para incluí-la.'
            for lado, ref in (('a', A), ('b', B)):   # coordenada junto a uma esquina: mostra o nome da transversal
                if ref[0] == 'pt' and not nomes.get(lado):
                    pt = Point(P(ref[1], ref[2])); proprio = {w['nome'] for w in ws}
                    perto = [(w['ls'].distance(pt), w['nome']) for w in vias if w['nome'] and w['nome'] not in proprio and w['dentro'] and VEICULAR(w) and w['tags']['highway'] not in ('service', 'track') and w['ls'].distance(pt) < 25]
                    if perto: nomes[lado] = 'esquina com ' + min(perto)[1]
            if A[0] == B[0] == 'pt' and nomes.get('a') and nomes.get('a') == nomes.get('b'):
                nomes = {}   # as duas pontas junto à mesma via: provavelmente é a própria via, sem nome no mapa
            ext_mapa = round(linha.length) if linha is not None else None
            if linha is not None and tracado == 'osm' and r['ext'] and abs(ext_mapa - r['ext']) > max(12, 0.25 * r['ext']):
                nota = f'No mapa o trecho mede cerca de {ext_mapa} m; a planilha indica {r["ext"]} m.'
            if linha is None: tracado = 'sem_local'
            obs = re.search(r'\(([^)]+)\)', r['via'])   # observação entre parênteses, ex.: "(rua não aberta)"
            if obs:
                o = obs.group(1).strip(); o = o[0].upper() + o[1:] + '.'
                nota = o + (' ' + nota if nota else '')
                oficial = oficial or re.sub(r'\s*\([^)]*\)', '', r['via']).strip()
            t = {'id': r['id'], 'via': r['via'], 'nome': nome_exibicao(r['via'], oficial),
                 'de': texto_ref(A, nomes.get('a')), 'ate': texto_ref(B, nomes.get('b')),
                 'ext': r['ext'], 'ext_mapa': ext_mapa, 'tracado': tracado,
                 'coords': [LL(*c) for c in linha.coords] if linha is not None else []}
            if nota: t['nota'] = nota
            trechos.append(t)
            print(f"  {r['id']:3} {t['nome'][:42]:42} planilha {r['ext']:5} m  mapa {ext_mapa if ext_mapa is not None else '-':>5}  {tracado}")
            if tracado == 'sem_local':
                print(f"        -> não localizado. Chave para ferramentas/ajustes.json: \"{chave_ajuste(bk, r['via'], r['a'], r['b'])}\"")
        saida[bk] = {'nome': BAIRROS[bk]['nome'], 'arquivo': os.path.basename(arq), 'titulo': titulo, 'revisao': rev, 'trechos': trechos}
    for k in set(ajustes) - usados:
        if not k.startswith('_'): print('   (ajuste sem uso — a planilha mudou?):', k)
    dados = {'formato': 1, 'gerado_em': datetime.datetime.now().strftime('%d/%m/%Y %H:%M'), 'bairros': saida}
    os.makedirs(SAIDA, exist_ok=True)
    with open(os.path.join(SAIDA, 'trechos.js'), 'w', encoding='utf-8') as f:
        f.write('// Gerado por ferramentas/gerar.py — não edite à mão.\nwindow.TRECHOS = ')
        json.dump(dados, f, ensure_ascii=False, separators=(',', ':'))
        f.write(';\n')
    tot = sum(len(b['trechos']) for b in saida.values())
    sem = sum(1 for b in saida.values() for t in b['trechos'] if t['tracado'] == 'sem_local')
    print(f'\nOK: {len(saida)} bairro(s), {tot} trechos ({sem} sem localização) -> mapa/dados/trechos.js')

# ---------------------------------------------------------------- mapa-base
def gerar_base():
    Z = MUNI.buffer(2500).envelope
    def lin(g, tol):
        g = g.simplify(tol); out = []
        for p in getattr(g, 'geoms', [g]):
            if p.is_empty: continue
            if p.geom_type == 'LineString': out.append([LL(x, y, 5) for x, y in p.coords])
            elif p.geom_type in ('Polygon',): out.append([LL(x, y, 5) for x, y in p.exterior.coords])
        return out
    def pol(g, tol=2, minimo=400):
        out = []
        for p in getattr(g, 'geoms', [g]):
            if p.geom_type != 'Polygon' or p.area < minimo: continue
            p = p.simplify(tol)
            out.append([[LL(x, y, 5) for x, y in p.exterior.coords]] + [[LL(x, y, 5) for x, y in r.coords] for r in p.interiors])
        return out
    CL = {'motorway': 1, 'trunk': 1, 'primary': 1, 'motorway_link': 2, 'trunk_link': 2, 'primary_link': 2, 'secondary': 2, 'secondary_link': 2, 'tertiary': 2, 'tertiary_link': 3}
    vi = {1: [], 2: [], 3: [], 4: []}; nomes = {}
    for w in vias:
        hw = w['tags']['highway']
        if not VEICULAR(w) or hw in ('track',) and not w['dentro']: continue
        if not w['ls'].intersects(Z): continue
        c = CL.get(hw, 4 if hw in ('service', 'track') else 3)
        if not w['dentro'] and c > 2: continue
        vi[c] += lin(w['ls'].intersection(Z), 1.5)
        if w['nome'] and c <= 3 and w['dentro']: nomes.setdefault(w['nome'], []).append(w['ls'])
    rotulos = []
    for n, ls in nomes.items():
        u = unary_union(ls)
        m = linemerge(u) if u.geom_type == 'MultiLineString' else u
        for parte in getattr(m, 'geoms', [m]):
            if parte.length < 90: continue
            m = parte.length / 2; a = parte.interpolate(max(0, m - 8)); b = parte.interpolate(min(parte.length, m + 8))
            rotulos.append([n, LL(a.x, a.y, 5), LL(b.x, b.y, 5), round(parte.length)])
    agua_el = carregar('agua')
    polys, riachos, pista = [], [], []
    for e in agua_el:
        t = e['tags']
        if e['type'] == 'relation' and t.get('natural') == 'water': polys.append(poligono_rel(e))
        elif e['type'] == 'way' and t.get('natural') == 'water' and len(e['geometry']) > 3:
            polys.append(Polygon([P(g['lat'], g['lon']) for g in e['geometry']]).buffer(0))
        elif e['type'] == 'way' and t.get('waterway'):
            riachos += lin(LineString([P(g['lat'], g['lon']) for g in e['geometry']]).intersection(Z), 3)
        elif e['type'] == 'way' and t.get('aeroway') == 'runway':
            pista += lin(LineString([P(g['lat'], g['lon']) for g in e['geometry']]), 1)
    costa = linemerge(unary_union([LineString([P(g['lat'], g['lon']) for g in e['geometry']]) for e in agua_el if e['type'] == 'way' and e['tags'].get('natural') == 'coastline']))
    mar = []
    for pedaco in split(Z, costa).geoms:   # terra à esquerda da linha de costa, água à direita
        rp = pedaco.representative_point()
        l = min(getattr(costa, 'geoms', [costa]), key=lambda l: l.distance(rp))
        s = l.project(rp); a = l.interpolate(max(0, s - 1)); b = l.interpolate(min(l.length, s + 1))
        if (b.x - a.x) * (rp.y - a.y) - (b.y - a.y) * (rp.x - a.x) < 0: mar.append(pedaco)
    agua = unary_union([p.intersection(Z) for p in polys] + mar)
    mascara = Z.difference(MUNI).difference(agua.buffer(1))
    bairros = {k: {'nome': v['nome'], 'poly': pol(v['geo'], 2, 0), 'centro': LL(*v['geo'].representative_point().coords[0], 5)} for k, v in BAIRROS.items()}
    viz = [[e['tags']['name'], round(e['center']['lat'], 4), round(e['center']['lon'], 4)] for e in carregar('vizinhos') if e['tags'].get('name') != 'Navegantes']
    TIPO = {'hospital': 'H', 'townhall': 'P', 'library': 'B', 'school': 'E', 'clinic': 'S', 'fire_station': 'C', 'police': 'D', 'terminal': 'A', 'ferry_terminal': 'F'}
    pontos = []
    for e in carregar('pontos'):
        t = e['tags']; n = t.get('name'); tp = t.get('amenity') or t.get('aeroway')
        c = e.get('center') or {'lat': e.get('lat'), 'lon': e.get('lon')}
        if not n or tp not in TIPO or c['lat'] is None: continue
        if tp == 'clinic' and not re.search(r'(unidade b|ubs|centro integrado|policl|pronto|upa|caps)', sem_acento(n)): continue
        if tp == 'school' and not re.search(r'(escola|centro educacional|colegio|cei|creche|nucleo)', sem_acento(n)): continue
        if not MUNI.contains(Point(P(c['lat'], c['lon']))): continue
        pontos.append([n, TIPO[tp], round(c['lat'], 5), round(c['lon'], 5)])
    base = {'limite': pol(MUNI, 3, 0), 'mascara': pol(mascara, 5, 0), 'bairros': bairros, 'vias': vi, 'rotulos': rotulos,
            'agua': pol(agua, 2.5), 'costa': lin(costa.intersection(Z), 3), 'riachos': riachos, 'pista': pista,
            'pontos': pontos, 'vizinhos': viz, 'caixa': [LL(*Z.bounds[:2], 4), LL(*Z.bounds[2:], 4)]}
    with open(os.path.join(SAIDA, 'base.js'), 'w', encoding='utf-8') as f:
        f.write('// Mapa-base de Navegantes. Dados © colaboradores do OpenStreetMap (ODbL). Gerado por ferramentas/gerar.py --base\nwindow.BASE = ')
        json.dump(base, f, ensure_ascii=False, separators=(',', ':')); f.write(';\n')
    print('mapa-base:', os.path.getsize(os.path.join(SAIDA, 'base.js')) // 1024, 'KB,', sum(len(v) for v in vi.values()), 'vias,', len(rotulos), 'rótulos,', len(pontos), 'pontos')

if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
    if '--base' in sys.argv or not os.path.exists(os.path.join(SAIDA, 'base.js')): gerar_base()
    processar()
