"""Linha de comando: sei-conversor ARQUIVOS... [-o PASTA] [-f md|json|ambos]."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from . import NOME, __version__
from .conversor import Cancelado, Opcoes, converter, nomes_base, salvar
from .saidas import interpretar_formatos
from .texto import formatar_milhar

EXTENSOES = {".pdf", ".zip"}


def _arquivos(entradas: list[str]) -> list[Path]:
    saida = []
    for e in entradas:
        p = Path(e)
        if p.is_dir():
            saida += sorted(q for q in p.iterdir() if q.suffix.lower() in EXTENSOES and q.is_file())
        else:
            saida.append(p)
    return saida


def criar_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="sei-conversor",
        description=f"{NOME}: converte processos do SEI (PDF ou ZIP) em Markdown e/ou JSON.",
    )
    ap.add_argument("entradas", nargs="+", metavar="ARQUIVO_OU_PASTA", help="arquivos .pdf/.zip ou pastas com eles")
    ap.add_argument("-o", "--saida", metavar="PASTA", help="pasta de saída (padrão: a mesma do arquivo)")
    ap.add_argument("-f", "--formato", default="ia", metavar="LISTA",
                    help="formatos separados por vírgula: md, json, chunks; atalhos ia (=md,json,chunks), "
                         "ambos (=md,json), tudo. Padrão: ia")
    ap.add_argument("--sem-tabelas", action="store_true", help="não detecta tabelas (mais rápido)")
    ap.add_argument("--sem-ocr", action="store_true", help="não faz OCR de páginas digitalizadas")
    ap.add_argument("--texto-integral", action="store_true",
                    help="mantém os rodapés de assinatura/autenticidade do SEI sem compactar")
    ap.add_argument("--marcas-pagina", choices=["visivel", "comentario", "nenhuma"], default="visivel",
                    help="marcador de página no texto: [Dnn p. N] (visivel), <!-- p. N --> (comentario) ou nenhum")
    ap.add_argument("--sem-marcas-pagina", action="store_true", help="atalho para --marcas-pagina nenhuma")
    ap.add_argument("--dados-pessoais", choices=["mascarar", "remover", "manter"], default="mascarar",
                    help="CPF, celulares, e-mails pessoais, RG e matrícula (padrão: mascarar)")
    ap.add_argument("--partes", type=int, default=150_000, metavar="TOKENS",
                    help="divide o .md em partes para chat acima deste nº de tokens estimados (0 = não dividir)")
    ap.add_argument("--chunk-alvo", type=int, default=700, metavar="TOKENS", help="tamanho-alvo dos trechos RAG")
    ap.add_argument("--chunk-max", type=int, default=1000, metavar="TOKENS", help="teto dos trechos RAG")
    ap.add_argument("--com-data", action="store_true", help="grava gerado_em (por padrão a saída é reprodutível)")
    ap.add_argument("-q", "--silencioso", action="store_true", help="mostra só erros")
    ap.add_argument("-V", "--versao", action="version", version=f"{NOME} {__version__}")
    return ap


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):  # console do Windows (cp1252/cp850) não quebra com nomes exóticos
        if fluxo is not None and hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(errors="replace")
    parser = criar_parser()
    args = parser.parse_args(argv)
    try:
        formatos = interpretar_formatos(args.formato)
        opcoes = Opcoes(
            tabelas=not args.sem_tabelas,
            ocr=not args.sem_ocr,
            compactar=not args.texto_integral,
            marcas_pagina="nenhuma" if args.sem_marcas_pagina else args.marcas_pagina,
            dados_pessoais=args.dados_pessoais,
            orcamento_partes=max(0, args.partes),
            chunk_alvo=args.chunk_alvo,
            chunk_max=args.chunk_max,
            com_data=args.com_data,
        )
    except ValueError as e:
        parser.error(str(e))
    if args.dados_pessoais == "manter":
        print("Aviso: dados pessoais serão mantidos nos arquivos (use só com finalidade justificada — LGPD).",
              file=sys.stderr)
    log = (lambda *a: None) if args.silencioso else (lambda *a: print(*a, file=sys.stderr, flush=True))

    def progresso(msg, frac):
        if frac is not None and not args.silencioso:
            print(f"\r[{frac:4.0%}] {msg[:90]:<90}", end="", file=sys.stderr, flush=True)

    falhas = 0
    arquivos = _arquivos(args.entradas)
    if not arquivos:
        print("Nenhum arquivo .pdf ou .zip encontrado.", file=sys.stderr)
        return 2
    bases = nomes_base(arquivos, Path(args.saida) if args.saida else None)
    for arq in arquivos:
        if not arq.is_file():
            print(f"ERRO: {arq}: arquivo não encontrado", file=sys.stderr)
            falhas += 1
            continue
        t0 = time.perf_counter()
        try:
            res = converter(arq, opcoes, progresso=progresso)
        except Cancelado:
            return 130
        except Exception as e:
            print(f"\nERRO: {arq}: {e}", file=sys.stderr)
            falhas += 1
            continue
        pasta = Path(args.saida) if args.saida else arq.parent
        gerados = salvar(res, pasta, formatos, bases[arq])
        tokens = f" (≈{formatar_milhar(res.tokens_estimados)} tokens, estimativa o200k)" if res.tokens_estimados else ""
        log(f"\r{arq.name}: {len(res.documentos)} documento(s), {res.total_paginas} página(s) "
            f"em {time.perf_counter() - t0:.1f}s{tokens} -> " + ", ".join(g.name for g in gerados))
        for g in gerados:  # contrato para scripts e agentes: caminho real de cada arquivo, um por linha
            real = os.path.realpath(g)
            print(real, flush=True)
            if os.path.normcase(real) != os.path.normcase(os.path.abspath(g)):
                log(f"  aviso: o sistema gravou {g.name} em {real}; use -o <pasta> para escolher outro local")
        for a in res.avisos:
            log(f"  aviso: {a}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
