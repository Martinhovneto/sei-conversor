# SEI Conversor — PDF/ZIP do SEI para Markdown e JSON

Converte processos exportados do **SEI** (PDF do processo, documentos impressos ou o ZIP do processo) em
**Markdown** e/ou **JSON** prontos para leitura, busca ou uso com IA (ChatGPT, Claude, RAG etc.).
Roda em **Windows** e **macOS** com instalador, sem precisar instalar Python, Tesseract ou qualquer outra coisa.

## O que ele faz além de "extrair texto"

| Recurso | Como |
|---|---|
| Separa o processo em documentos | Cabeçalho que o navegador imprime (`SEI/ÓRGÃO - 1234567 - Despacho`), **carimbo do "PDF do processo"** (`Título (1234567) SEI 00000.000000/0000-00 / pg. N`), marcadores do PDF, bloco final "código verificador/CRC" e peças da AGU (Sapiens) |
| Metadados de cada documento | Número SEI, tipo, título, processo (com dígito verificador do NUP), unidade de origem e destino ("À DC (de ordem)"), data, natureza (assinado, minuta, sem assinatura), assinaturas (SEI e AGU Sapiens), CRC, processo onde foi juntado, documentos compostos e cópias |
| Grafo do processo | Quem assinou o quê, quem encaminhou a quem, que documento cita qual, processos juntados, empresas (CNPJ válido, inclusive alfanumérico), pregões/contratos/empenhos e normas citadas — cada relação com documento e página para conferir |
| Remove ruído | Data/URL/"1/2" do navegador, carimbos, timbre repetido; rodapés de assinatura viram uma linha: `> Assinado eletronicamente por Fulano (Cargo) em 05/03/2024 às 14:32.` |
| Títulos para IA | Cláusulas numeradas viram títulos (`### 5. DA EXECUÇÃO`); timbre deixa de ser título |
| Tabelas | Tabelas com bordas viram tabelas Markdown (itens/preços de licitações) |
| OCR em português embutido | Páginas digitalizadas e trechos com ligaduras ilegíveis (fonte Calibri do Word) |
| ZIP do SEI | PDF, HTML (inclusive ISO-8859-1), DOCX, TXT, imagens e ZIP dentro de ZIP |
| LGPD | CPF, celulares, e-mails pessoais, RG, matrícula SIAPE e chaves de acesso mascarados por padrão em **todas** as saídas |
| Citação de folhas | `[D03 p. 23]` no início de cada página (documento D03, página 23 do PDF) |

## Instalação

Quando os pacotes estiverem publicados, baixe o instalador na página **Releases** do repositório:

- **Windows 10/11 (64 bits):** `SEI-Conversor-x.y.z-Windows-x64-Instalador.exe`. Instala na pasta do usuário
  (não pede administrador), cria atalho no Menu Iniciar e, opcionalmente, no menu **Enviar para** do Explorador
  (clique direito no PDF/ZIP → Enviar para → SEI Conversor).
  Como o instalador não é assinado digitalmente, o SmartScreen pode avisar: **Mais informações → Executar assim mesmo**.
  Para instalar para todos os usuários em `C:\Program Files`, rode o instalador como administrador com `/ALLUSERS`.
- **Windows sem instalar (portátil):** `SEI-Conversor-x.y.z-Windows-x64-Portatil.zip`. Descompacte em qualquer pasta e
  abra `SEI Conversor.exe` (a linha de comando é `sei-conversor.exe`, na mesma pasta).
- **macOS:** escolha `SEI-Conversor-x.y.z-macOS-AppleSilicon.dmg` para Macs com chips Apple da série M, ou `SEI-Conversor-x.y.z-macOS-Intel.dmg` para Macs Intel. O macOS 11+ é o alvo declarado do projeto; a compatibilidade efetiva depende da validação de cada pacote.
  Em **menu Apple → Sobre Este Mac**, confira o chip ou processador antes de baixar. Abra o DMG e arraste o aplicativo para **Aplicativos**.
  Os pacotes não são notarizados pela Apple. Na primeira abertura, o Gatekeeper pode bloquear o aplicativo. Após verificar a origem e a integridade do download, tente abri-lo e, se necessário, use **Ajustes do Sistema → Privacidade e Segurança → Abrir Mesmo Assim** (quando disponível). Não desative globalmente as proteções do macOS.
  A disponibilidade de cada DMG depende da aprovação da compilação e dos testes correspondentes.

### Validação e distribuição dos instaladores

As versões para Windows e macOS são compiladas separadamente pelo GitHub Actions. Na branch principal, os pacotes testados são enviados a um Release em rascunho, evitando a cota de artefatos temporários do Actions. O rascunho não equivale a uma publicação pública. A distribuição depende da aprovação dos testes e da revisão final. Para macOS, a rotina prevista monta cada DMG, verifica a assinatura disponível e executa o conversor e a interface gráfica. A notarização oficial da Apple permanece pendente.

## Uso

**Janela:** abra o SEI Conversor, clique em *Adicionar arquivos…*, escolha as saídas e clique em *Converter*.
Os arquivos saem ao lado do original (ou na pasta escolhida).

**Linha de comando** (instalada junto: `sei-conversor.exe` no Windows, `SEI Conversor.app/Contents/MacOS/sei-conversor`
no macOS; na versão da Microsoft Store, `sei-conversor` no terminal):

```
sei-conversor processo.pdf                     # processo.md, processo.json e processo.chunks.jsonl
sei-conversor pasta_com_pdfs -o saida -f md    # só o Markdown
sei-conversor processo.zip --sem-tabelas       # mais rápido
sei-conversor processo.pdf -q                  # imprime só os caminhos gerados (útil para scripts e agentes)
```

Opções: `-f md,json,chunks` (atalhos `ia` = os três, `ambos` = md,json, `tudo`), `--dados-pessoais mascarar|remover|manter`,
`--partes TOKENS` (divide o .md acima de 150 mil tokens; `0` desliga), `--marcas-pagina visivel|comentario|nenhuma`,
`--chunk-alvo`/`--chunk-max`, `--com-data`, `--sem-tabelas`, `--sem-ocr`, `--texto-integral`, `-o PASTA`.

## Arquivos gerados e como usar com IA

| Arquivo | Para quê |
|---|---|
| `processo.md` | **Cole ou anexe no ChatGPT/Claude/Gemini.** Tem o bloco "Para IA" (como citar), o Índice, o **Mapa do processo** (grafo em texto) e cada documento entre `<documento id="D03" …>` e `</documento>`. Escreva a pergunta **depois** do arquivo. |
| `processo.parte1de3.md`… | Gerados quando o .md passa de ~150 mil tokens: cada parte repete Índice e Mapa e nunca corta um documento ao meio. |
| `processo.chunks.jsonl` | **Para RAG** (LangChain, LlamaIndex, Chroma…): trechos de ~700 tokens com cabeçalho de contexto dentro de `text` e 16 metadados escalares. LangChain: `JSONLoader(arq, jq_schema=".", content_key="text", json_lines=True, metadata_func=lambda r, m: r["metadata"])`. |
| `processo.json` | **Para programas**: metadados de cada documento e o grafo em `grafo` (formato node-link). |

Nunca envie o `.md` e o `.json` juntos ao chat: o texto está nos dois e o custo dobra. As contagens de tokens são
estimativas para o tokenizador o200k (GPT); outros modelos podem contar mais.

### Grafo (`grafo` no .json)

Carrega direto no NetworkX: `networkx.node_link_graph(dados["grafo"], edges="edges")`. Nós: `Processo`, `Documento`,
`Pessoa` (só signatários), `Unidade`, `PessoaJuridica` (só CNPJ com dígito verificador válido) e `Referencia`
(pregão, contrato, ata, ordem de serviço, empenho). Arestas: `INTEGRA`, `JUNTADO_EM`, `PARTE_DE`, `ASSINOU`,
`EMITIDO_POR`, `ENCAMINHA_A`, `CITA`, `CITA_PROCESSO`, `MENCIONA`, `REFERE`; toda aresta traz `ev`
(`{"d": "D03", "p": 70, "chunk": "<id do trecho>"}`) para conferir. Extraído por regras fixas, sem IA: a ausência de
uma relação não prova que ela não exista.

| Ferramenta | Mapeamento |
|---|---|
| Neo4j (import CSV) | `id` → `id:ID`, `tipo` → `:LABEL`; arestas `source`/`target`/`tipo` → `:START_ID`/`:END_ID`/`:TYPE` |
| LightRAG `insert_custom_kg` | `entity_name` ← `rotulo`, `entity_type` ← `tipo`, `src_id`/`tgt_id` ← `source`/`target`, `keywords` ← `tipo`, `weight` ← `n`, `source_id` ← `ev[].chunk` |
| Microsoft GraphRAG (BYOG) | entidades ← nós; relações ← arestas com `weight` = `n`; `text_unit_ids` ← `ev[].chunk` (trechos do `.chunks.jsonl`) |

### Dados pessoais (LGPD)

Por padrão o conversor **mascara** CPF (`***.982.247-**`), celulares, e-mails pessoais (gmail, hotmail…), RG,
matrícula SIAPE e chaves de acesso, em todas as saídas. Nomes e cargos de signatários (agentes públicos), CNPJ,
telefones fixos, e-mails institucionais e endereços são mantidos. `--dados-pessoais remover` troca por
`[CPF removido]`; `manter` só com finalidade justificada. Mascarar reduz a exposição, mas não é anonimização
(LGPD, art. 12): a saída continua contendo dados pessoais (nomes de agentes públicos), e quem converte passa a ser
controlador desse tratamento.

## Por que não usar direto o markitdown, marker, docling ou pymupdf4llm?

Avaliados em set/2026 (estrelas no GitHub): microsoft/markitdown (~187 mil), datalab-to/marker (~40 mil),
MinerU, docling, firecrawl/anydoc (~22 mil), pymupdf4llm. Nenhum trata o SEI (separação por documento,
assinaturas, CRC, rodapés). Entre os motores, o **PyMuPDF** é o mais rápido em CPU e é a base deste projeto.
Medido num processo real do SEI (301 páginas, impressão do navegador):

| | Tempo | Caracteres ilegíveis (`�`) |
|---|---|---|
| pymupdf4llm 1.28 (modo padrão, com pymupdf-layout) | ~11 s / 40 páginas | 957 em 40 páginas |
| pymupdf4llm 1.28 (modo legado) | ~10,5 s / 40 páginas | 0 |
| **SEI Conversor 2** (texto, tabelas, OCR parcial, grafo e trechos RAG) | **~30 s / 301 páginas** | **1 em 301 páginas** |
| SEI Conversor `--sem-tabelas --sem-ocr` | ~2 s / 301 páginas | — |

Também evita dependências pesadas (numpy, onnxruntime, torch): o instalador do Windows tem ~27 MB e os DMGs do macOS ~43–46 MB.
marker/MinerU/docling usam modelos de IA (GPU recomendada, instaladores de GBs): melhores em layouts
científicos complexos, desnecessários para documentos administrativos.

## Windows com controle de aplicativos

- **Controle Inteligente de Aplicativos (Smart App Control):** bloqueia programas sem assinatura digital e **não tem
  lista de exceções por aplicativo** — nem o instalador nem a versão portátil passam. Opções: desligá-lo em
  *Segurança do Windows → Controle de aplicativos e navegador* (desde as atualizações de abril/2026 do Windows 11
  24H2/25H2 dá para religar sem reinstalar o Windows, mas religado ele volta a bloquear o programa) ou assinar o
  código com um certificado de assinatura de código de uma autoridade certificadora. O Azure Artifact Signing não
  emite certificado público para empresas no Brasil.
- **App Control for Business (WDAC) / AppLocker da empresa:** crie a exceção na política central (Intune/GPO).
  Com AppLocker nas regras padrão, instalar com `/ALLUSERS` em `C:\Program Files` basta. Com WDAC, use a versão
  portátil descompactada por um administrador em `C:\Program Files\SEI Conversor` e uma regra de caminho
  (`New-CIPolicyRule -FilePathRule 'C:\Program Files\SEI Conversor\*'`) numa política suplementar — regras de
  caminho só valem em pastas graváveis apenas por administradores, e o instalador executa um arquivo temporário
  em `%TEMP%` que a regra não cobre.

## Limitações conhecidas

- A separação em documentos é heurística. Funciona melhor com o "PDF do processo" (carimbo em cada página) e com
  PDFs impressos pelo navegador; anexos sem carimbo, cabeçalho nem marcador podem ficar juntos do documento seguinte.
  As regras foram calibradas num processo real (DNOCS, 301 páginas); processos de outros órgãos podem ter variações.
- O grafo só traz o que tem padrão verificável: pessoas = só quem assinou; empresas = só CNPJ com dígito verificador
  válido (o papel da empresa — contratada, licitante — não é inferido); homônimos são unidos e grafias diferentes
  do mesmo nome ficam separadas.
- O OCR usa o modelo rápido do Tesseract (`tessdata_fast`): confira nomes, CPFs e valores nas páginas indicadas
  em `paginas_com_ocr`.
- Tabelas sem bordas saem como texto corrido. Planilhas `.xlsx`/`.pptx`/`.odt` dentro do ZIP não são convertidas (aparecem nos avisos).
- PDFs protegidos por senha não são abertos.

## Desenvolvimento

```
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-build.txt
python -m pytest -q
python -m sei_conversor                            # janela
python -m sei_conversor processo.pdf               # linha de comando
pyinstaller --noconfirm packaging/sei_conversor.spec
```

Os instaladores são gerados pelo GitHub Actions (`.github/workflows/instaladores.yml`) em Windows, macOS Apple
Silicon e macOS Intel a cada push; para publicar uma versão, crie uma tag: `git tag v1.0.0 && git push origin v1.0.0`.

## Licença

AGPL-3.0 (exigência do PyMuPDF, que é AGPL ou licença comercial da Artifex). Uso interno não obriga a publicar
nada; se distribuir uma versão modificada, distribua também o código-fonte. Os dados de OCR
(`sei_conversor/recursos/tessdata/por.traineddata`, de tesseract-ocr/tessdata_fast) são Apache-2.0.
