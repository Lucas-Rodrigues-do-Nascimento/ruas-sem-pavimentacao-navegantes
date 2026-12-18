# Ruas sem pavimentação · Navegantes/SC

Mapa interativo do município com os trechos de ruas sem pavimentação, gerado a partir das planilhas por bairro.

## Abrir o mapa

On-line: **https://ruas-sem-pavimentacao-navegantes.vercel.app** (publicado pela Vercel a cada envio para o GitHub, branch `main`).

No computador: dê dois cliques em `mapa/index.html`. Precisa de internet só para a biblioteca de mapas e as fontes; os dados ficam na pasta `mapa/dados/`.

Links diretos (no fim do endereço):

- `#navegantes`: município inteiro, com o resumo por bairro
- `#centro`, `#gravata`, `#meia-praia`, `#sao-domingos`...: um bairro
- `#centro-5`: abre já no trecho 5 do Centro

## Incluir ou atualizar uma planilha

1. Copie `planilhas/MODELO - novo bairro.xlsx`, preencha e salve na pasta `planilhas/` (o nome do arquivo é livre).
2. Dê dois cliques em `atualizar.bat`.
3. O mapa abre atualizado. A janela mostra, trecho a trecho, a extensão da planilha e a medida no mapa, e avisa o que não conseguiu localizar.

O bairro é reconhecido pelo título da linha 1 (`... DO BAIRRO <NOME> - ...`). Se não estiver lá, vale o nome do arquivo.

Referências aceitas nas colunas "Nº ref. A" e "Nº ref. B":

| Texto | Significado |
|---|---|
| `Início`, `Do início`, `ao Fim`, `Até o final` | pontas da rua |
| `Esquina com Rua X` ou só `Rua X` | cruzamento com a Rua X (rodovias como `Marginal BR 470` também são reconhecidas) |
| `nº 123` | número da casa (o mapa não tem a numeração: posição aproximada, linha tracejada) |
| `LAT: -26.89, LON: -48.64` | coordenada exata (a mais precisa) |

Para atualizar uma revisão, é só substituir o arquivo do bairro na pasta e rodar `atualizar.bat` de novo.

## Corrigir um trecho à mão

Quando a rua não existe no OpenStreetMap (beco, servidão, rua nova) ou o traçado automático não ficou certo, o mais simples é colocar coordenadas `LAT/LON` nas colunas de referência da planilha.

Se não der para mexer na planilha, use `ferramentas/ajustes.json`. Cada entrada fixa o desenho de um trecho:

```json
"gravata|externa a|inicio|ate o final": {
  "coords": [[-26.8301, -48.6402], [-26.8312, -48.6399]],
  "tracado": "ajuste",
  "nota": "Localização informada pela equipe."
}
```

A chave é `bairro|nome da via|ref A|ref B`, sem acentos e em minúsculas. O `atualizar.bat` mostra a chave de cada trecho que não conseguiu localizar; é só copiar.
`tracado` pode ser `ajuste` (linha contínua) ou `estimado` (linha tracejada).

## Atualizar o mapa-base (ruas novas, loteamentos)

O mapa-base vem do OpenStreetMap e fica guardado em `ferramentas/cache/`. Para baixar de novo:

```
python ferramentas/baixar_osm.py --forcar
python ferramentas/gerar.py --base
```

Ruas que faltarem no mapa podem ser cadastradas no próprio OpenStreetMap (openstreetmap.org) e entram na próxima atualização.

## Ligar a um sistema (API)

A página lê os trechos de `mapa/dados/trechos.js`. Para ler de um sistema, edite a linha de configuração em `mapa/index.html`:

```html
<script>window.CONFIG = { api: "https://seu-sistema/api/ruas-sem-pavimentacao" };</script>
```

A API deve devolver um JSON neste formato (o mesmo do arquivo). Se a API falhar, a página usa o arquivo local.

```json
{
  "formato": 1,
  "gerado_em": "18/12/2026 11:30",
  "bairros": {
    "centro": {
      "nome": "Centro",
      "arquivo": "CENTRO.xlsx",
      "revisao": "17/12/26",
      "trechos": [
        {
          "id": 1,
          "via": "Rua Saulo Muller Junior",
          "nome": "Rua Saulo Müller Júnior",
          "de": "Início da rua",
          "ate": "fim da rua",
          "ext": 62,
          "tracado": "osm",
          "nota": "texto opcional",
          "coords": [[-26.893497, -48.644946], [-26.893832, -48.644967]]
        }
      ]
    }
  }
}
```

- As chaves dos bairros (`centro`, `gravata`, `meia-praia`...) são o nome sem acentos, com hífens.
- `coords` é a lista de pontos `[latitude, longitude]` do trecho; se estiver vazia, o trecho aparece só na lista.
- `tracado`: `osm`, `ajuste`, `aproximado`, `estimado` ou `sem_local`.

## Estrutura

```
planilhas/              planilhas por bairro (+ modelo)
mapa/index.html         a página
mapa/dados/base.js      mapa-base de Navegantes (gerado)
mapa/dados/trechos.js   trechos (gerado a partir das planilhas)
ferramentas/gerar.py    gera os dados
ferramentas/baixar_osm.py  baixa o mapa-base do OpenStreetMap
ferramentas/ajustes.json   correções manuais de traçado
atualizar.bat           atalho: gera e abre o mapa
```

Requer Python 3 (as bibliotecas são instaladas pelo `atualizar.bat`). Dados cartográficos © colaboradores do OpenStreetMap (ODbL).
