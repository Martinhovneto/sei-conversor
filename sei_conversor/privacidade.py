"""LGPD: mascaramento de dados pessoais aplicado uma vez, logo após a extração.

Mascarar reduz a exposição, mas não é anonimização (LGPD, art. 12). Nomes e cargos de signatários
(agentes públicos), CNPJ, telefones fixos, e-mails institucionais/corporativos e endereços são mantidos.
"""

from __future__ import annotations

import re
from collections import Counter

from .texto import cpf_valido

MODOS = ("mascarar", "remover", "manter")

# o ponto final de frase depois do CPF é permitido ("CPF 529.982.247-25."); ".\d" não
RE_CPF = re.compile(r"(?<![\d./-])(\d{3})\.(\d{3})\.(\d{3})-(\d{2})(?![\d/-]|\.\d)")
# rotulado: aceita formatação parcial ("529982247-25", "529 982 247 25"); só mascara com DV válido
RE_CPF_ROTULO = re.compile(r"(?P<r>\bCPF(?:/MF)?\s*(?:n[º°o]\.?\s*)?:?\s*)"
                           r"(?P<c>\d{3}[.\s]?\d{3}[.\s]?\d{3}[-\s]?\d{2})(?![\d/-]|\.\d)", re.I)
RE_CELULAR = re.compile(
    r"(?<![\d/.-])(?:(?P<ddd>\(\d{2}\)|\b\d{2})\s?)?9\d{4}-\d{4}(?![\d/-])"
    r"|(?<![\d/.-])(?P<ddd2>\(\d{2}\))\s?9\d{8}(?!\d)")
RE_EMAIL_PESSOAL = re.compile(
    r"\b(?P<u>[A-Za-z0-9._%+-]{1,64})@(?P<d>(?:gmail|hotmail|outlook|yahoo|bol|uol|terra|icloud|live|msn|ig|globo)"
    r"\.com(?:\.br)?)\b", re.I)
RE_RG = re.compile(r"\b(?P<r>RG|R\.G\.|Carteira de Identidade|C[ée]dula de Identidade)\s*(?:n[º°o]\.?\s*)?:?\s*"
                   r"(?P<v>\d[\d.\-]{4,13}[\dXx])\b")
RE_SIAPE = re.compile(r"\b(?P<r>SIAPE|Matr[íi]cula(?:\s+SIAPE)?)\s*(?:n[º°o]\.?\s*)?:?\s*\d{5,8}\b")
RE_CHAVE = re.compile(r"\b(?P<r>chave de acesso)\s*:?\s*(?=[0-9a-z]{0,15}\d)[0-9a-z]{6,16}\b", re.I)


def mascarar(texto: str, modo: str = "mascarar") -> tuple[str, Counter]:
    cont: Counter = Counter()
    if modo == "manter" or not texto:
        return texto, cont
    rem = modo == "remover"

    def cpf(m):
        cont["cpf" if cpf_valido(m.group(0)) else "cpf_dv_invalido"] += 1
        return "[CPF removido]" if rem else f"***.{m.group(2)}.{m.group(3)}-**"

    def cpf_rot(m):
        c = re.sub(r"\D", "", m["c"])
        if not cpf_valido(c):
            return m.group(0)
        cont["cpf"] += 1
        return m["r"] + ("[CPF removido]" if rem else f"***.{c[3:6]}.{c[6:9]}-**")

    def cel(m):
        cont["celular"] += 1
        if rem:
            return "[celular removido]"
        ddd = m["ddd"] or m["ddd2"]
        if ddd:
            ddd = ddd if ddd.startswith("(") else f"({ddd})"
            return f"{ddd} 9****-****"
        return "9****-****"

    def email(m):
        cont["email_pessoal"] += 1
        return "[e-mail removido]" if rem else f"{m['u'][0]}***@{m['d']}"

    def rotulado(chave, sufixo_m, sufixo_r):
        def f(m):
            cont[chave] += 1
            return f"{m['r']} {sufixo_r if rem else sufixo_m}"
        return f

    texto = RE_CPF.sub(cpf, texto)
    texto = RE_CPF_ROTULO.sub(cpf_rot, texto)
    texto = RE_CELULAR.sub(cel, texto)
    texto = RE_EMAIL_PESSOAL.sub(email, texto)
    texto = RE_RG.sub(rotulado("rg", "[omitido]", "[removido]"), texto)
    texto = RE_SIAPE.sub(rotulado("siape", "[omitido]", "[removido]"), texto)
    texto = RE_CHAVE.sub(lambda m: (cont.update(["chave_acesso"]) or
                                    f"chave de acesso {'[removida]' if rem else '[omitida]'}"), texto)
    return texto, cont
