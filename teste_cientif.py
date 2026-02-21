import fitz  # PyMuPDF
import sys
import os
import re
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

class ExtratorGeometricoV4:
    def __init__(self):
        pass

    def calcular_padroes_da_linha(self, spans):
        """
        Define o que é 'Normal' (tamanho e baseline) para uma linha.
        ESTRATÉGIA: Prioriza palavras reais (A-Z) para definir a âncora.
        Se a linha for só matemática, usa a estatística geral.
        """
        # 1. Tenta pegar apenas spans que contêm letras (ignora números e símbolos isolados)
        # Isso evita que frações como 4/100 distorçam a média da linha
        spans_texto = [s for s in spans if re.search(r'[a-zA-Z]', s["text"])]
        
        # Se não tiver texto (é uma linha só de fórmula), usa todos os spans
        if not spans_texto:
            spans_texto = spans

        # Filtra spans vazios ou invisíveis
        spans_uteis = [s for s in spans_texto if s["text"].strip()]
        
        if not spans_uteis:
            return None, None

        # Coleta dados
        tamanhos = [s["size"] for s in spans_uteis]
        baselines = [s["origin"][1] for s in spans_uteis]

        # --- LÓGICA DA ÂNCORA ---
        # O tamanho padrão é a moda (valor mais frequente)
        # MAS, se houver disputa, preferimos o tamanho MAIOR (texto corpo) ao menor (nota/expoente)
        contagem_tam = {t: tamanhos.count(t) for t in set(tamanhos)}
        max_freq = max(contagem_tam.values())
        # Pega todos os tamanhos que aparecem com a frequência máxima
        candidatos_tam = [t for t, freq in contagem_tam.items() if freq == max_freq]
        # Desempate: escolhe o maior tamanho (assume que o texto principal é maior que o expoente)
        tam_padrao = max(candidatos_tam)

        # Para a baseline (linha de base), usamos a moda dos spans que possuem o tamanho padrão
        # Isso evita que a baseline seja calculada em cima do denominador de uma fração
        spans_no_tamanho_correto = [s for s in spans_uteis if abs(s["size"] - tam_padrao) < 0.1]
        
        if spans_no_tamanho_correto:
            bases_filtradas = [s["origin"][1] for s in spans_no_tamanho_correto]
            base_padrao = max(set(bases_filtradas), key=bases_filtradas.count)
        else:
            base_padrao = max(set(baselines), key=baselines.count)

        return tam_padrao, base_padrao

    def analisar_pagina(self, page, num_pag):
        # Extrai dicionário com ligaduras preservadas para evitar caracteres estranhos
        blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_LIGATURES | fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
        
        html_pag = f"<div class='pagina'><h2>--- Página {num_pag} ---</h2>"

        for block in blocks:
            if "lines" not in block: continue
            
            block_html = "<p>"
            
            for line in block["lines"]:
                spans = line["spans"]
                if not spans: continue

                # PASSO 1: Definir a âncora (O que é o "Normal" desta linha?)
                tam_padrao, base_padrao = self.calcular_padroes_da_linha(spans)
                
                if tam_padrao is None: continue # Linha vazia

                # PASSO 2: Processar cada pedaço
                for span in spans:
                    texto = span["text"]
                    
                    # Limpeza de caracteres especiais quebrados (os losangos pretos)
                    # Remove caracteres não imprimíveis ou substitui comuns
                    texto = (texto.replace("\uFFFD", "") # Remove o caractere de erro ''
                                  .replace("&", "&amp;")
                                  .replace("<", "&lt;")
                                  .replace(">", "&gt;"))
                    
                    if not texto.strip():
                        block_html += " "
                        continue

                    tam_atual = span["size"]
                    base_atual = span["origin"][1]
                    flags = span["flags"]
                    
                    # --- CALIBRAÇÃO FINA (Ajuste estes valores se necessário) ---
                    # Diferença de tamanho para considerar "pequeno"
                    diff_tam = tam_padrao - tam_atual
                    
                    # Diferença de altura (y aumenta para baixo)
                    # positivo = mais para baixo (subscrito), negativo = mais para cima (sobrescrito)
                    diff_base = base_atual - base_padrao 
                    
                    is_sub = False
                    is_sup = False

                    # Regra 1: Tamanho menor + Deslocamento
                    if diff_tam > 0.5: # Se for menor que o padrão
                        if diff_base > 1.0:   # Desceu
                            is_sub = True
                        elif diff_base < -1.0: # Subiu
                            is_sup = True
                    
                    # Regra 2: Tamanho igual (ou quase), mas deslocamento forte (ex: frações grandes)
                    else:
                        if diff_base > 2.5:    # Desceu muito
                            is_sub = True
                        elif diff_base < -2.5: # Subiu muito
                            is_sup = True

                    # Estilos (Negrito/Itálico)
                    style_open = ""
                    style_close = ""
                    
                    if is_sub:
                        style_open += "<sub>"
                        style_close = "</sub>" + style_close
                    elif is_sup:
                        style_open += "<sup>"
                        style_close = "</sup>" + style_close
                    
                    # Negrito (bit 4) e Itálico (bit 1)
                    if flags & 2**4: 
                        style_open += "<b>"
                        style_close = "</b>" + style_close
                    if flags & 2**1: 
                        style_open += "<i>"
                        style_close = "</i>" + style_close

                    # Correção visual para frações (simulação)
                    # Se tivermos um número sobrescrito seguido imediatamente de um subscrito,
                    # visualmente parece uma fração sem a barra. Adicionamos uma barra visual?
                    # Por enquanto, mantemos original para não estragar fórmulas químicas.
                    
                    block_html += f"{style_open}{texto}{style_close}"

                block_html += " " # Espaço seguro entre spans
            
            block_html += "</p>"
            html_pag += block_html
        
        html_pag += "</div>"
        return html_pag

# --- GERADOR DE RELATÓRIO ---
def gerar_relatorio():
    app = QApplication(sys.argv)
    fname, _ = QFileDialog.getOpenFileName(None, "Selecione o PDF do ENEM", "", "PDF Files (*.pdf)")
    
    if not fname: return

    doc = fitz.open(fname)
    extrator = ExtratorGeometricoV4()
    
    print("Processando...")
    conteudo_html = ""
    
    # Processa todas as páginas
    for i, page in enumerate(doc):
        print(f"Pagina {i+1}...")
        conteudo_html += extrator.analisar_pagina(page, i+1)

    # CSS para facilitar a leitura e debug visual
    css = """
    <style>
        body { font-family: 'Segoe UI', sans-serif; line-height: 1.6; color: #222; padding: 20px; max-width: 900px; margin: 0 auto; }
        .pagina { border: 1px solid #ddd; padding: 40px; margin-bottom: 30px; box-shadow: 0 0 10px rgba(0,0,0,0.05); background: white; }
        h2 { color: #444; border-bottom: 2px solid #eee; padding-bottom: 10px; }
        p { margin-bottom: 15px; text-align: justify; }
        
        /* Cores sutis para identificar sub/sob sem atrapalhar a leitura */
        sub { color: #b71c1c; } /* Vermelho escuro */
        sup { color: #0d47a1; } /* Azul escuro */
        b { color: #000; }
    </style>
    """
    
    html_final = f"<html><head><meta charset='utf-8'>{css}</head><body>{conteudo_html}</body></html>"
    
    with open("resultado_v4_corrigido.html", "w", encoding="utf-8") as f:
        f.write(html_final)
        
    os.startfile("resultado_v4_corrigido.html") # Abre no navegador (Windows)

if __name__ == "__main__":
    gerar_relatorio()