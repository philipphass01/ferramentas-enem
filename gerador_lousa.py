import fitz  # PyMuPDF
import tkinter as tk
from tkinter import filedialog
import os

# --- CONFIGURAÇÕES ---
COLUNAS = 6  # Quantas páginas lado a lado
LINHAS = 5   # Quantas páginas uma embaixo da outra
# ---------------------

def selecionar_arquivo():
    root = tk.Tk()
    root.withdraw()
    print("Janela de seleção aberta. Escolha o arquivo PDF...")
    file_path = filedialog.askopenfilename(
        title="Selecione o PDF de Questões",
        filetypes=[("Arquivos PDF", "*.pdf")]
    )
    return file_path

def criar_lousa():
    # 1. Pede o arquivo
    input_pdf = selecionar_arquivo()
    
    if not input_pdf:
        print("Cancelado: Nenhum arquivo selecionado.")
        return

    print(f"Lendo arquivo: {os.path.basename(input_pdf)}...")
    
    # 2. Abre o PDF
    src_doc = fitz.open(input_pdf)
    total_pages = len(src_doc)
    
    if total_pages == 0:
        print("PDF vazio.")
        return

    # 3. Tamanho base
    largura_pg = src_doc[0].rect.width
    altura_pg = src_doc[0].rect.height

    # 4. Cria a página gigante
    doc_saida = fitz.open()
    largura_total = largura_pg * COLUNAS
    altura_total = altura_pg * LINHAS
    pagina_gigante = doc_saida.new_page(width=largura_total, height=altura_total)
    
    print(f"Montando grade {COLUNAS}x{LINHAS}...")

    # 5. Cola as páginas
    max_paginas = COLUNAS * LINHAS
    for i in range(min(total_pages, max_paginas)):
        coluna_atual = i % COLUNAS
        linha_atual = i // COLUNAS
        
        x = coluna_atual * largura_pg
        y = linha_atual * altura_pg
        
        retangulo_alvo = fitz.Rect(x, y, x + largura_pg, y + altura_pg)
        pagina_gigante.show_pdf_page(retangulo_alvo, src_doc, i, keep_proportion=True)

    # 6. Salva
    nome_final = os.path.join(os.path.dirname(input_pdf), "LOUSA_FINAL.pdf")
    doc_saida.save(nome_final)
    
    print("-" * 30)
    print(f"SUCESSO! Arquivo criado em:\n{nome_final}")
    print("-" * 30)

if __name__ == "__main__":
    criar_lousa()