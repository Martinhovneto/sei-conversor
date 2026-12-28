"""Interface gráfica (Tkinter, já incluso no Python) para Windows e macOS."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import NOME, __version__
from .conversor import Cancelado, Opcoes, converter, nomes_base, salvar
from .pdf import pasta_recursos
from .texto import formatar_milhar

EXTENSOES = (".pdf", ".zip")


def abrir_pasta(pasta: Path):
    try:
        pasta = Path(os.path.realpath(pasta))  # o Explorador roda fora do pacote MSIX: usa o caminho real
        if sys.platform == "win32":
            os.startfile(str(pasta))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(pasta)])
        else:
            subprocess.Popen(["xdg-open", str(pasta)])
    except Exception:
        pass


class App:
    def __init__(self, root: tk.Tk, iniciais: list[str]):
        self.root = root
        self.fila: queue.Queue = queue.Queue()
        self.cancelar = threading.Event()
        self.trabalhando = False
        self.ultima_pasta: Path | None = None
        self.arquivos: list[Path] = []

        root.title(f"{NOME} {__version__} — PDF/ZIP do SEI para Markdown/JSON")
        root.minsize(820, 600)
        self._icone()

        principal = ttk.Frame(root, padding=12)
        principal.pack(fill="both", expand=True)

        ttk.Label(principal, text="1. Escolha os arquivos exportados do SEI (PDF do processo ou ZIP):",
                  font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        quadro_lista = ttk.Frame(principal)
        quadro_lista.pack(fill="both", expand=True, pady=(4, 4))
        self.lista = tk.Listbox(quadro_lista, height=7, selectmode="extended", activestyle="none")
        barra = ttk.Scrollbar(quadro_lista, orient="vertical", command=self.lista.yview)
        self.lista.configure(yscrollcommand=barra.set)
        self.lista.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")

        botoes = ttk.Frame(principal)
        botoes.pack(fill="x")
        ttk.Button(botoes, text="Adicionar arquivos…", command=self.adicionar_arquivos).pack(side="left")
        ttk.Button(botoes, text="Adicionar pasta…", command=self.adicionar_pasta).pack(side="left", padx=6)
        ttk.Button(botoes, text="Remover selecionados", command=self.remover).pack(side="left")
        ttk.Button(botoes, text="Limpar", command=self.limpar).pack(side="left", padx=6)

        ttk.Label(principal, text="2. Saída:", font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(12, 0))
        saida = ttk.Frame(principal)
        saida.pack(fill="x", pady=(4, 0))
        self.var_md = tk.BooleanVar(value=True)
        self.var_json = tk.BooleanVar(value=True)
        self.var_chunks = tk.BooleanVar(value=True)
        ttk.Checkbutton(saida, text="Markdown para IA (.md)", variable=self.var_md).pack(side="left")
        ttk.Checkbutton(saida, text="JSON com grafo (.json)", variable=self.var_json).pack(side="left", padx=12)
        ttk.Checkbutton(saida, text="Trechos para RAG (.chunks.jsonl)", variable=self.var_chunks).pack(side="left")

        pasta = ttk.Frame(principal)
        pasta.pack(fill="x", pady=(6, 0))
        self.var_mesma = tk.BooleanVar(value=True)
        ttk.Checkbutton(pasta, text="Salvar na mesma pasta de cada arquivo", variable=self.var_mesma,
                        command=self._alternar_pasta).pack(side="left")
        self.var_pasta = tk.StringVar(value=str(Path.home() / "Documents"))
        self.ent_pasta = ttk.Entry(pasta, textvariable=self.var_pasta, state="disabled")
        self.ent_pasta.pack(side="left", fill="x", expand=True, padx=6)
        self.btn_pasta = ttk.Button(pasta, text="Escolher…", command=self.escolher_pasta, state="disabled")
        self.btn_pasta.pack(side="left")

        ttk.Label(principal, text="3. Opções:", font=("TkDefaultFont", 10, "bold")).pack(anchor="w", pady=(12, 0))
        opc = ttk.Frame(principal)
        opc.pack(fill="x", pady=(4, 0))
        self.var_tabelas = tk.BooleanVar(value=True)
        self.var_ocr = tk.BooleanVar(value=True)
        self.var_compactar = tk.BooleanVar(value=True)
        self.var_paginas = tk.BooleanVar(value=True)
        ttk.Checkbutton(opc, text="Detectar tabelas", variable=self.var_tabelas).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(opc, text="OCR em páginas digitalizadas (português)", variable=self.var_ocr).grid(row=0, column=1, sticky="w", padx=12)
        ttk.Checkbutton(opc, text="Compactar rodapés de assinatura/autenticidade", variable=self.var_compactar).grid(row=1, column=0, sticky="w")
        ttk.Checkbutton(opc, text="Marcar número das páginas", variable=self.var_paginas).grid(row=1, column=1, sticky="w", padx=12)
        self.var_partes = tk.BooleanVar(value=True)
        ttk.Checkbutton(opc, text="Dividir em partes para chat acima de 150 mil tokens",
                        variable=self.var_partes).grid(row=2, column=0, sticky="w")
        dp = ttk.Frame(opc)
        dp.grid(row=2, column=1, sticky="w", padx=12)
        ttk.Label(dp, text="Dados pessoais:").pack(side="left")
        self.var_dados = tk.StringVar(value="Mascarar (recomendado)")
        self.cmb_dados = ttk.Combobox(dp, textvariable=self.var_dados, state="readonly", width=34,
                                      values=["Mascarar (recomendado)", "Remover", "Manter (exige finalidade justificada)"])
        self.cmb_dados.pack(side="left", padx=4)

        acoes = ttk.Frame(principal)
        acoes.pack(fill="x", pady=(14, 4))
        self.btn_converter = ttk.Button(acoes, text="Converter", command=self.iniciar)
        self.btn_converter.pack(side="left")
        self.btn_cancelar = ttk.Button(acoes, text="Cancelar", command=self.cancelar.set, state="disabled")
        self.btn_cancelar.pack(side="left", padx=6)
        self.btn_abrir = ttk.Button(acoes, text="Abrir pasta de saída", state="disabled",
                                    command=lambda: self.ultima_pasta and abrir_pasta(self.ultima_pasta))
        self.btn_abrir.pack(side="left")

        self.progresso = ttk.Progressbar(principal, mode="determinate", maximum=1000)
        self.progresso.pack(fill="x", pady=(6, 2))
        self.var_status = tk.StringVar(value="Pronto.")
        ttk.Label(principal, textvariable=self.var_status).pack(anchor="w")
        self.log = ScrolledText(principal, height=8, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True, pady=(4, 0))

        # macOS: arquivos soltos no ícone do app / "Abrir com".
        try:
            root.createcommand("::tk::mac::OpenDocument", lambda *p: self.adicionar(p))
        except Exception:
            pass
        self.adicionar(iniciais)
        root.after(100, self._processar_fila)

    # --- utilidades -------------------------------------------------------
    def _icone(self):
        try:
            img = tk.PhotoImage(file=str(pasta_recursos() / "icone.png"))
            self.root.iconphoto(True, img)
            self._img = img
        except Exception:
            pass

    def _alternar_pasta(self):
        estado = "disabled" if self.var_mesma.get() else "normal"
        self.ent_pasta.configure(state=estado)
        self.btn_pasta.configure(state=estado)

    def escrever(self, texto: str):
        self.log.configure(state="normal")
        self.log.insert("end", texto + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def adicionar(self, caminhos):
        for c in caminhos:
            p = Path(c)
            if p.is_dir():
                self.adicionar(sorted(str(q) for q in p.iterdir() if q.suffix.lower() in EXTENSOES))
            elif p.suffix.lower() in EXTENSOES and p.is_file() and p not in self.arquivos:
                self.arquivos.append(p)
                self.lista.insert("end", f"{p.name}    —    {p.parent}")

    def adicionar_arquivos(self):
        caminhos = filedialog.askopenfilenames(
            title="Escolha PDF ou ZIP do SEI",
            filetypes=[("PDF ou ZIP", "*.pdf *.PDF *.zip *.ZIP"), ("Todos os arquivos", "*.*")],
        )
        self.adicionar(caminhos)

    def adicionar_pasta(self):
        pasta = filedialog.askdirectory(title="Escolha uma pasta com PDFs/ZIPs")
        if pasta:
            self.adicionar([pasta])

    def remover(self):
        for i in reversed(self.lista.curselection()):
            self.lista.delete(i)
            del self.arquivos[i]

    def limpar(self):
        self.lista.delete(0, "end")
        self.arquivos.clear()

    def escolher_pasta(self):
        pasta = filedialog.askdirectory(title="Pasta de saída")
        if pasta:
            self.var_pasta.set(pasta)

    # --- conversão --------------------------------------------------------
    def iniciar(self):
        if self.trabalhando:
            return
        if not self.arquivos:
            messagebox.showinfo(NOME, "Adicione pelo menos um arquivo PDF ou ZIP.")
            return
        formatos = tuple(f for f, v in (("md", self.var_md), ("json", self.var_json), ("chunks", self.var_chunks))
                         if v.get())
        if not formatos:
            messagebox.showinfo(NOME, "Marque pelo menos um formato de saída.")
            return
        modo = {"Remover": "remover"}.get(self.var_dados.get(), "manter" if self.var_dados.get().startswith("Manter")
                                          else "mascarar")
        if modo == "manter" and not messagebox.askyesno(
                NOME, "Os arquivos conterão CPF, celulares e e-mails pessoais. Use só com finalidade justificada "
                      "(LGPD art. 7º §3º). Continuar?"):
            return
        opcoes = Opcoes(tabelas=self.var_tabelas.get(), ocr=self.var_ocr.get(), compactar=self.var_compactar.get(),
                        marcas_pagina="visivel" if self.var_paginas.get() else "nenhuma", dados_pessoais=modo,
                        orcamento_partes=150_000 if self.var_partes.get() else 0)
        pasta_fixa = None if self.var_mesma.get() else Path(self.var_pasta.get())
        self.cancelar.clear()
        self.trabalhando = True
        self.btn_converter.configure(state="disabled")
        self.btn_cancelar.configure(state="normal")
        self.progresso["value"] = 0
        threading.Thread(target=self._trabalhar, args=(list(self.arquivos), opcoes, formatos, pasta_fixa),
                         daemon=True).start()

    def _trabalhar(self, arquivos, opcoes, formatos, pasta_fixa):
        total = len(arquivos)
        ok = 0
        bases = nomes_base(arquivos, pasta_fixa)
        for k, arq in enumerate(arquivos):
            def progresso(msg, frac, k=k):
                self.fila.put(("progresso", ((k + (frac or 0)) / total, msg)))
            t0 = time.perf_counter()
            try:
                res = converter(arq, opcoes, progresso=progresso, cancelar=self.cancelar)
                pasta = pasta_fixa or arq.parent
                gerados = salvar(res, pasta, formatos, bases[arq])
                ok += 1
                tokens = (f" (≈{formatar_milhar(res.tokens_estimados)} tokens, estimativa o200k; outros modelos podem "
                          "contar mais)") if res.tokens_estimados else ""
                self.fila.put(("log", f"✔ {arq.name}: {len(res.documentos)} documento(s), {res.total_paginas} página(s) "
                                      f"em {time.perf_counter() - t0:.1f}s{tokens} → " + ", ".join(g.name for g in gerados)))
                for a in res.avisos:
                    self.fila.put(("log", f"   aviso: {a}"))
                self.fila.put(("pasta", pasta))
            except Cancelado:
                self.fila.put(("log", "Conversão cancelada."))
                break
            except Exception as e:
                self.fila.put(("log", f"✖ {arq.name}: {e}"))
        self.fila.put(("fim", (ok, total)))

    def _processar_fila(self):
        try:
            while True:
                tipo, dado = self.fila.get_nowait()
                if tipo == "progresso":
                    frac, msg = dado
                    self.progresso["value"] = int(frac * 1000)
                    self.var_status.set(msg[:110])
                elif tipo == "log":
                    self.escrever(dado)
                elif tipo == "pasta":
                    self.ultima_pasta = dado
                    self.btn_abrir.configure(state="normal")
                elif tipo == "fim":
                    ok, total = dado
                    self.trabalhando = False
                    self.btn_converter.configure(state="normal")
                    self.btn_cancelar.configure(state="disabled")
                    self.progresso["value"] = 1000 if ok == total else self.progresso["value"]
                    self.var_status.set(f"Concluído: {ok} de {total} arquivo(s) convertido(s).")
        except queue.Empty:
            pass
        self.root.after(100, self._processar_fila)


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        try:  # texto nítido em telas com escala (125%, 150%...)
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    # Executável sem console (Windows): stdout/stderr são None.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    argv = sys.argv[1:] if argv is None else argv
    root = tk.Tk()
    App(root, [a for a in argv if not a.startswith("-psn_")])  # -psn_ é passado pelo macOS antigo
    if os.environ.get("SEI_CONVERSOR_AUTOTESTE"):  # CI: prova que a janela abre no executável gerado
        root.after(1500, root.destroy)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
