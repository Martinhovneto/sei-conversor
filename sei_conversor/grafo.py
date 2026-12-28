"""Grafo do processo (node-link, compatível com networkx.node_link_graph) e "Mapa do processo" em texto.

Determinístico: só relações com padrão verificável (estrutura do SEI, assinatura, dígito verificador).
Toda aresta traz evidência {d: rótulo do documento, p: página do PDF, chunk: id do trecho RAG}.
"""

from __future__ import annotations

from collections import Counter

from . import entidades
from .texto import estimar_tokens, formatar_milhar, slug

ORDEM_TIPOS = {"Processo": 0, "Documento": 1, "Pessoa": 2, "Unidade": 3, "PessoaJuridica": 4, "Referencia": 5}
COBERTURA = ("Pessoa = só signatários; PessoaJuridica = só CNPJ com dígito verificador válido; Referencia = só "
             "número/ano explícitos; a ausência de uma aresta não prova a ausência da relação")
PAPEL_PROC = {"principal": 0, "juntado": 1, "origem": 2, "citado": 3}


def _rotulo_pessoa(nomes: list[str]) -> str:
    melhor = max(nomes, key=lambda n: (sum(1 for c in n if c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ "), -nomes.index(n)))
    if melhor.isupper():
        minus = {"de", "da", "do", "das", "dos", "e"}
        melhor = " ".join(p.lower() if p.lower() in minus else p.capitalize() for p in melhor.split())
    return melhor


class _Construtor:
    def __init__(self, chunks: list[dict]):
        self.nos: dict[str, dict] = {}
        self.arestas: dict[tuple, dict] = {}
        self.trechos: dict[str, list[tuple[int, int, str]]] = {}
        for c in chunks:
            m = c["metadata"]
            self.trechos.setdefault(m["doc"], []).append((m["pagina_inicio"], m["pagina_fim"], c["id"]))

    def no(self, id_: str, tipo: str, **attrs) -> dict:
        n = self.nos.get(id_)
        if n is None:
            n = self.nos[id_] = {"id": id_, "tipo": tipo, **attrs}
        else:
            for k, v in attrs.items():
                if n.get(k) in (None, "", []) and v not in (None, "", []):
                    n[k] = v
        return n

    def chunk(self, d: str, p: int | None, ultimo: bool = False) -> str | None:
        lista = self.trechos.get(d, [])
        if not lista:
            return None
        if p is None:
            return lista[0][2]
        cands = [c for c in lista if c[0] <= p <= c[1]] or lista
        return cands[-1][2] if ultimo else cands[0][2]

    def aresta(self, origem: str, tipo: str, destino: str, d: str, paginas, ultimo: bool = False, **props):
        chave = (origem, tipo, destino)
        a = self.arestas.get(chave)
        if a is None:
            a = self.arestas[chave] = {"source": origem, "target": destino, "key": tipo, "tipo": tipo, **props,
                                       "n": 0, "ev": []}
        paginas = list(paginas) or [None]
        a["n"] += len(paginas)
        for p in paginas:
            ev = {"d": d, "p": p, "chunk": self.chunk(d, p, ultimo)}
            if ev not in a["ev"]:
                a["ev"].append(ev)

    def exportar(self, graph: dict) -> dict:
        for a in self.arestas.values():
            a["ev"] = sorted(a["ev"], key=lambda e: (e["p"] if e["p"] is not None else -1, e["d"]))[:5]
        nos = sorted(self.nos.values(), key=lambda n: (ORDEM_TIPOS[n["tipo"]], n["id"]))
        arestas = sorted(self.arestas.values(), key=lambda a: (a["source"], a["tipo"], a["target"]))
        return {"directed": True, "multigraph": True, "graph": graph, "nodes": nos, "edges": arestas}


def montar(res, chunks: list[dict]) -> dict:
    g = _Construtor(chunks)
    docs = res.documentos
    por_numero: dict[str, object] = {}
    for d in docs:
        for n in [d.numero_sei] + list(d.aliases):
            if n and n not in por_numero:
                por_numero[n] = d
    conteineres = {c["numero_sei"]: c for c in res.conteineres}

    def papel_proc(nup: str) -> str:
        if nup == res.processo:
            return "principal"
        if any(d.juntado and d.juntado.get("processo") == nup for d in docs) or \
                any(c.get("processo") == nup for c in res.conteineres):
            return "juntado"
        if any(d.processo == nup for d in docs):
            return "origem"
        return "citado"

    def proc(nup: str):
        from .texto import nup_valido
        pid = f"proc:{nup}"
        papel = papel_proc(nup)
        n = g.no(pid, "Processo", rotulo=nup, nup_valido=nup_valido(nup), papel=papel)
        if PAPEL_PROC[papel] < PAPEL_PROC.get(n["papel"], 9):
            n["papel"] = papel
        return pid

    for c in res.conteineres:
        g.no(c["id"], "Documento", rotulo=f"SEI {c['numero_sei']} {c.get('titulo') or ''}".strip(), d=None,
             sei=c["numero_sei"], tipo_doc=None, data=None, pag=[c["pagina_inicio"], c["pagina_fim"]],
             natureza=None, presente=True, conteiner=True, aliases=[])
        if c.get("processo"):
            primeiro = next((d for d in docs if d.parte_de == c["id"]), None)
            if primeiro:
                g.aresta(c["id"], "INTEGRA", proc(c["processo"]), primeiro.rotulo, [primeiro.pagina_inicio],
                         paginas_no_processo=c.get("paginas_no_processo"))

    pessoas: dict[str, dict] = {}
    for d in docs:
        g.no(d.id, "Documento", rotulo=f"{d.rotulo} {d.titulo or d.tipo or d.origem}", d=d.rotulo,
             sei=d.numero_sei, tipo_doc=d.tipo, data=d.data,
             pag=[d.pagina_inicio, d.pagina_fim] if d.pagina_inicio else None, natureza=d.natureza,
             presente=True, conteiner=False, aliases=list(d.aliases))
        p1 = [d.pagina_inicio]
        if d.processo:
            g.aresta(d.id, "INTEGRA", proc(d.processo), d.rotulo, p1)
        if d.juntado and d.juntado.get("processo") and d.juntado["processo"] != d.processo and not d.parte_de:
            g.aresta(d.id, "JUNTADO_EM", proc(d.juntado["processo"]), d.rotulo, p1, sei=d.juntado.get("sei"),
                     paginas_no_processo=d.juntado.get("paginas_no_processo"))
        if d.parte_de:
            g.aresta(d.id, "PARTE_DE", d.parte_de, d.rotulo, p1)
        for a in d.assinaturas:
            pid = f"pes:{slug(a['nome'])}"
            info = pessoas.setdefault(pid, {"nomes": [], "cargos": set(), "docs": [], "datas": []})
            info["nomes"].append(a["nome"])
            if a.get("cargo"):
                info["cargos"].add(a["cargo"])
            info["docs"].append(d.rotulo)
            if a.get("iso"):
                info["datas"].append(a["iso"][:10])
            g.no(pid, "Pessoa")
            g.aresta(pid, "ASSINOU", d.id, d.rotulo, d.evidencias.get(("assinou", slug(a["nome"])), p1), ultimo=True,
                     cargo=a.get("cargo"), data=a["iso"][:10] if a.get("iso") else None, hora=a.get("hora"),
                     fonte=a.get("fonte", "sei"))
        inst = d.instancia or "sei"
        if d.unidade:
            uid = f"und:{inst}:{d.unidade}"
            g.no(uid, "Unidade", rotulo=d.unidade, instancia=inst)
            g.aresta(d.id, "EMITIDO_POR", uid, d.rotulo, p1)
        if d.destino:
            uid = f"und:{inst}:{d.destino['unidade']}"
            g.no(uid, "Unidade", rotulo=d.destino["unidade"], instancia=inst)
            g.aresta(d.id, "ENCAMINHA_A", uid, d.rotulo, p1, de_ordem=d.destino.get("de_ordem", False))
        for n in d.documentos_sei_citados:
            pags = d.evidencias.get(("cita", n), p1)
            alvo = por_numero.get(n)
            if alvo is not None and alvo is not d:
                props = {"como": n} if n != alvo.numero_sei else {}
                g.aresta(d.id, "CITA", alvo.id, d.rotulo, pags, **props)
            elif n in conteineres:
                g.aresta(d.id, "CITA", conteineres[n]["id"], d.rotulo, pags)
            elif alvo is None:
                cid = f"doc:{inst}:{n}"
                g.no(cid, "Documento", rotulo=d.rotulos_citacao.get(n) or f"SEI {n}", d=None, sei=n, tipo_doc=None,
                     data=None, pag=None, natureza=None, presente=False, conteiner=False, aliases=[])
                g.aresta(d.id, "CITA", cid, d.rotulo, pags)
        for nup in d.processos_citados:
            if nup != d.processo:
                g.aresta(d.id, "CITA_PROCESSO", proc(nup), d.rotulo, d.evidencias.get(("proc", nup), p1))
        for c in d.cnpjs:
            pj = f"pj:{c['cnpj'].replace('.', '').replace('/', '').replace('-', '')}"
            g.no(pj, "PessoaJuridica", rotulo=c["cnpj"], nome=c.get("nome"))
            g.aresta(d.id, "MENCIONA", pj, d.rotulo, c.get("paginas") or p1)
        if d.natureza != "minuta":
            for r in d.referencias:
                rid = _id_ref(r)
                g.no(rid, "Referencia", rotulo=entidades.rotulo_referencia(r), tipo_ref=r["tipo"], orgao=r.get("orgao"))
                g.aresta(d.id, "REFERE", rid, d.rotulo, r.get("paginas") or p1)
    for pid, info in pessoas.items():
        rot = _rotulo_pessoa(info["nomes"])
        cargos = sorted(info["cargos"])
        papel = "usuario_externo" if any("usuário externo" in c.lower() or "usuario externo" in c.lower()
                                          for c in cargos) else "agente_publico"
        docs_p = list(dict.fromkeys(info["docs"]))
        datas = sorted(info["datas"])
        desc = f"{rot}: assinou {len(docs_p)} documento(s) ({', '.join(docs_p)})"
        if cargos:
            desc += f" como {'; '.join(cargos)}"
        if datas:
            desc += f", de {datas[0]} a {datas[-1]}" if datas[0] != datas[-1] else f", em {datas[0]}"
        g.no(pid, "Pessoa").update(rotulo=rot, papel=papel, cargos=cargos, n_assinaturas=len(info["nomes"]),
                                   descricao=desc + ".")
    graph = {"schema": "sei-conversor/grafo@1", "processo": res.processo, "fonte_sha256": res.fonte_sha256,
             "metodo": "regras determinísticas (estrutura do SEI + regex com dígito verificador), sem IA",
             "cobertura": COBERTURA}
    return g.exportar(graph)


def _id_ref(r: dict) -> str:
    if r["tipo"] == "empenho":
        return f"ref:empenho:{r['numero']}"
    return f"ref:{r['tipo']}:{r['numero']}/{r['ano']}:{r.get('orgao') or '?'}"


# --------------------------------------------------------------------------
# Mapa do processo (texto para o LLM, estilo "incident": cada nó com seus vizinhos)
# --------------------------------------------------------------------------

def _faixas(rotulos: list[str]) -> str:
    nums = sorted({int(r[1:]) for r in rotulos if r and r[1:].isdigit()})
    largura = max((len(r) - 1 for r in rotulos if r), default=2)
    partes, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        a, b = f"D{nums[i]:0{largura}d}", f"D{nums[j]:0{largura}d}"
        partes.append(a if i == j else f"{a}–{b}")
        i = j + 1
    return ", ".join(partes)


def _limitar(itens: list[str], n: int = 12) -> str:
    if len(itens) <= n:
        return "; ".join(itens)
    return "; ".join(itens[:n]) + f"; +{len(itens) - n} (lista completa no JSON)"


def _cita(ev: list[dict], k: int = 3) -> str:
    return " ".join(f"[{e['d']} p. {e['p']}]" if e["p"] is not None else f"[{e['d']}]" for e in ev[:k])


def mapa(res, grafo: dict, limite_tokens: int = 6000) -> str:
    nos = {n["id"]: n for n in grafo["nodes"]}
    arestas = grafo["edges"]
    docs = {d.id: d for d in res.documentos}

    def secao_linha_tempo() -> list[str]:
        itens = []
        for d in sorted((d for d in res.documentos if d.data),
                        key=lambda d: (d.data, min((a.get("hora") or "") for a in d.assinaturas) if d.assinaturas else "", d.ordem)):
            hora = min((a["hora"] for a in d.assinaturas if a.get("hora")), default=None)
            partes = [f"{d.data}{' ' + hora if hora else ''}", f"{d.rotulo} {d.titulo or d.tipo or ''}".strip()
                      + (f" (SEI {d.numero_sei})" if d.numero_sei else "")]
            if d.unidade or d.destino:
                u = d.unidade or "?"
                if d.destino:
                    u += f" → {d.destino['unidade']}" + (" (de ordem)" if d.destino.get("de_ordem") else "")
                partes.append(u)
            if d.assinaturas:
                nomes = list(dict.fromkeys(a["nome"] for a in d.assinaturas))
                partes.append(", ".join(nomes[:3]) + (f" +{len(nomes) - 3}" if len(nomes) > 3 else ""))
            itens.append("- " + " · ".join(partes))
        return itens

    def secao_processos() -> list[str]:
        itens = []
        procs = sorted((n for n in grafo["nodes"] if n["tipo"] == "Processo"),
                       key=lambda n: (PAPEL_PROC.get(n.get("papel"), 9), n["id"]))
        for n in procs:
            membros = [docs[a["source"]].rotulo for a in arestas
                       if a["target"] == n["id"] and a["tipo"] in ("INTEGRA", "JUNTADO_EM") and a["source"] in docs]
            linha = f"- {n['rotulo']} ({n.get('papel')})"
            if n.get("nup_valido") is False:
                linha += " — dígito verificador inválido"
            if membros:
                linha += f" — documentos: {_faixas(membros)}"
            citado = [a for a in arestas if a["target"] == n["id"] and a["tipo"] == "CITA_PROCESSO"]
            if citado:
                linha += " · citado em " + _cita([e for a in citado for e in a["ev"]])
            itens.append(linha)
        return itens

    def secao_compostos() -> list[str]:
        itens = []
        for c in res.conteineres:
            partes = [d.rotulo for d in res.documentos if d.parte_de == c["id"]]
            pg = c.get("paginas_no_processo")
            itens.append(f"- SEI {c['numero_sei']} \"{c.get('titulo') or ''}\"" +
                         (f" (juntado em {c['processo']}, pág. {pg[0]}–{pg[1]})" if c.get("processo") and pg else "") +
                         f" — contém {_faixas(partes)}")
        for d in res.documentos:
            for al in d.aliases:
                itens.append(f"- {d.rotulo} (SEI {d.numero_sei}) também aparece como SEI {al}")
        return itens

    def secao_pessoas(evid: bool) -> list[str]:
        itens = []
        for n in sorted((n for n in grafo["nodes"] if n["tipo"] == "Pessoa"), key=lambda n: n["id"]):
            ass = [a for a in arestas if a["source"] == n["id"] and a["tipo"] == "ASSINOU"]
            partes = []
            for a in ass:
                d = docs.get(a["target"])
                if d is None:
                    continue
                det = ", ".join(x for x in (a.get("cargo"), a.get("data")) if x)
                partes.append(f"{d.rotulo}" + (f" ({det})" if det else "") + (f" {_cita(a['ev'], 1)}" if evid else ""))
            itens.append(f"- {n.get('rotulo')} — {_limitar(partes)}")
        return itens

    def secao_citacoes(max_ext: int) -> list[str]:
        itens = []
        for d in res.documentos:
            cit = [a for a in arestas if a["source"] == d.id and a["tipo"] == "CITA"]
            internos, externos = [], []
            for a in cit:
                alvo = nos.get(a["target"], {})
                if alvo.get("presente") and alvo.get("d"):
                    internos.append(f"{alvo['d']}" + (f" (como SEI {a['como']})" if a.get("como") else "") +
                                    f" {_cita(a['ev'], 1)}")
                elif alvo.get("conteiner"):
                    internos.append(f"SEI {alvo.get('sei')} (composto) {_cita(a['ev'], 1)}")
                else:
                    externos.append(f"SEI {alvo.get('sei')}")
            if not internos and not externos:
                continue
            linha = f"- {d.rotulo} cita: " + (_limitar(internos) if internos else "—")
            if externos and max_ext:
                linha += f"; +{len(externos)} externo(s): " + ", ".join(externos[:max_ext]) + \
                         (" …" if len(externos) > max_ext else "")
            itens.append(linha)
        return itens

    def secao_empresas() -> list[str]:
        itens = []
        for n in [n for n in grafo["nodes"] if n["tipo"] == "PessoaJuridica"][:30]:
            ev = [e for a in arestas if a["target"] == n["id"] for e in a["ev"]]
            nome = f" ({n['nome']})" if n.get("nome") else ""
            itens.append(f"- {n['rotulo']}{nome} — citado em {_cita(ev)}")
        return itens

    def secao_referencias() -> list[str]:
        itens = []
        for n in [n for n in grafo["nodes"] if n["tipo"] == "Referencia"][:30]:
            ev = [e for a in arestas if a["target"] == n["id"] for e in a["ev"]]
            itens.append(f"- {n['rotulo']} — {_cita(ev)}")
        return itens

    def secao_normas(top: int) -> list[str]:
        total, anos = Counter(), {}
        for d in res.documentos:
            total.update(d.normas)
            for k, c in d.anos_normas.items():
                anos.setdefault(k, Counter()).update(c)
        if not total:
            return []
        itens = [f"{entidades.rotulo_norma(k, anos)} ({v}×)" for k, v in sorted(total.items(), key=lambda kv: (-kv[1], kv[0]))[:top]]
        return ["- " + "; ".join(itens)]

    def montar_texto(max_ext: int, evid: bool, top_normas: int) -> str:
        blocos = [
            ("Linha do tempo", secao_linha_tempo()),
            ("Processos", secao_processos()),
            ("Documentos compostos e cópias", secao_compostos()),
            ("Pessoas que assinaram", secao_pessoas(evid)),
            ("Citações entre documentos", secao_citacoes(max_ext)),
            ("Empresas (CNPJ com dígito verificador válido)", secao_empresas()),
            ("Licitações, contratos e empenhos citados", secao_referencias()),
            ("Normas mais citadas", secao_normas(top_normas)),
        ]
        linhas = ["## Mapa do processo", "",
                  "> Relações extraídas por regras fixas (sem IA). [Dnn p. N] indica onde conferir. "
                  "A ausência de uma relação não prova que ela não exista.", ""]
        for titulo, itens in blocos:
            if itens:
                linhas += [f"### {titulo}", *itens, ""]
        return "\n".join(linhas).rstrip() + "\n"

    for max_ext, evid, top in ((5, True, 15), (0, True, 15), (0, False, 15), (0, False, 5)):
        txt = montar_texto(max_ext, evid, top)
        if estimar_tokens(txt) <= limite_tokens:
            return txt
    return txt


def resumo_tokens(n: int) -> str:
    return f"≈{formatar_milhar(n)} tokens (estimativa o200k)"
