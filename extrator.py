import sys
import os
import re
import json
import shutil
import fitz  # PyMuPDF
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QPushButton, QLabel, QFileDialog, 
                             QSplitter, QTextEdit, QMessageBox, QGraphicsView, 
                             QGraphicsScene, QGraphicsPixmapItem)
from PyQt6.QtCore import Qt, QEvent
from PyQt6.QtGui import QPixmap, QImage, QPainter, QFont, QWheelEvent, QAction

# --- CONFIGURAÇÕES GLOBAIS ---
# Aumentado para 4.0 para garantir nitidez total em monitores 1080p/4K
ZOOM_RENDER_PDF = 4.0  
PASTA_SAIDA = "BANCO_QUESTOES_FINAL"
PASTA_IMAGENS = "temp_imgs"

# Configuração de Alto DPI para o Qt não borrar a interface
os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
os.environ["QT_SCALE_FACTOR"] = "1"

# --- VISUALIZADOR DE PDF AVANÇADO ---
class VisualizadorPro(QGraphicsView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | 
                            QPainter.RenderHint.SmoothPixmapTransform |
                            QPainter.RenderHint.TextAntialiasing)
        
        # Configuração de Arrastar (Pan)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        
        # Remove barras de rolagem feias (opcional, mas limpa o visual)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        
        self.scene_obj = QGraphicsScene(self)
        self.setScene(self.scene_obj)
        self._pixmap_item = None

    def carregar_imagem(self, pixmap):
        self.scene_obj.clear()
        self._pixmap_item = QGraphicsPixmapItem(pixmap)
        self.scene_obj.addItem(self._pixmap_item)
        self.scene_obj.setSceneRect(self._pixmap_item.boundingRect())
        
        # Ajusta zoom inicial para caber na largura
        self.fitInView(self._pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, event: QWheelEvent):
        # Zoom suave com a roda do mouse
        fator = 1.15
        if event.angleDelta().y() > 0:
            self.scale(fator, fator)
        else:
            self.scale(1 / fator, 1 / fator)

# --- MOTOR DE EXTRAÇÃO ---

def limpar_pastas():
    if not os.path.exists(PASTA_SAIDA): os.makedirs(PASTA_SAIDA)
    if os.path.exists(PASTA_IMAGENS): shutil.rmtree(PASTA_IMAGENS)
    os.makedirs(PASTA_IMAGENS)

def extrair_imagem_arquivo(doc, xref, questao_id, index):
    """Extrai e salva imagem do PDF para disco"""
    try:
        base_image = doc.extract_image(xref)
        image_bytes = base_image["image"]
        ext = base_image["ext"]
        filename = f"{questao_id}_img_{index}.{ext}"
        filepath = os.path.join(PASTA_IMAGENS, filename)
        
        with open(filepath, "wb") as f:
            f.write(image_bytes)
        return os.path.abspath(filepath).replace("\\", "/")
    except:
        return None

def analisar_conteudo_misto(doc, page_num, bbox_questao, questao_id):
    """
    A MÁGICA: Coleta texto e imagens e ordena por posição Y.
    Isso garante que a imagem apareça no lugar certo do texto.
    """
    page = doc[page_num]
    items = [] # Lista mista de {tipo: 'texto'|'imagem', y: float, conteudo: ...}
    
    # 1. Coletar Blocos de Texto
    text_blocks = page.get_text("dict")["blocks"]
    col_center = page.rect.width / 2
    q_x0, q_y0, q_x1, q_y1 = bbox_questao
    
    # Define largura da coluna para cálculos de alinhamento
    col_width = (q_x1 - q_x0)
    
    for b in text_blocks:
        if "lines" not in b: continue
        bx0, by0, bx1, by1 = b["bbox"]
        
        # Verifica se o bloco está dentro da área da questão (com margem de erro)
        if by0 >= q_y0 - 5 and by1 <= q_y1 + 10:
            # Verifica coluna (Esquerda ou Direita)
            if bx0 >= q_x0 - 20 and bx1 <= q_x1 + 20:
                items.append({
                    "tipo": "texto",
                    "y": by0,
                    "bloco": b,
                    "x0": bx0 - q_x0 # Posição relativa X para indentação
                })

    # 2. Coletar Imagens
    image_list = page.get_images(full=True)
    for i, img in enumerate(image_list):
        xref = img[0]
        try:
            img_bbox = page.get_image_bbox(img)
            iy0, iy1 = img_bbox.y0, img_bbox.y1
            
            # Verifica se imagem está na área da questão
            if iy0 >= q_y0 and iy1 <= q_y1:
                if img_bbox.x0 >= q_x0 - 20 and img_bbox.x1 <= q_x1 + 20:
                    # Extrai arquivo
                    path = extrair_imagem_arquivo(doc, xref, questao_id, i)
                    if path:
                        items.append({
                            "tipo": "imagem",
                            "y": iy0, # Ordena pelo topo da imagem
                            "path": path
                        })
        except: pass

    # 3. Ordenar tudo por Y (Cima para Baixo)
    items.sort(key=lambda x: x["y"])
    
    return items, col_width

def gerar_html_final(items, col_width):
    html = """
    <style>
        body { font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 14px; line-height: 1.6; color: #222; }
        
        /* CORREÇÃO AQUI: Mudei text-indent de 30px para 0px */
        p { margin-bottom: 10px; text-align: justify; text-indent: 0px; margin-top: 0; }
        
        /* Estilo das Alternativas */
        .alternativa { 
            font-family: 'Segoe UI', Tahoma, sans-serif; 
            color: #222;      
            font-size: 14px;  
            display: block;
            margin-top: 8px;
            text-indent: 0px; 
            padding-left: 0px;
        }
        
        /* Estilo das Referências */
        .referencia { 
            text-align: right; 
            font-size: 11px; 
            color: #555; 
            display: block; 
            margin-top: 5px;
            text-indent: 0px;
            line-height: 1.3;
        }
        
        .img-container { text-align: center; margin: 15px 0; text-indent: 0px; }
        .titulo-q { color: #D32F2F; font-size: 18px; font-weight: bold; margin-bottom: 15px; text-indent: 0px;}
    </style>
    """
    
    proxima_alt = "A"
    
    # Regex Rígida para Referências (Exige vírgula, ex: "SILVA, L.")
    padrao_ref_strict = re.compile(r"^[A-ZÁÀÂÃÉÊÍÓÔÕÚÇÑ]{2,}(?:;\s[A-ZÁÀÂÃÉÊÍÓÔÕÚÇÑ]{2,})*,\s[A-Z\.]")

    for item in items:
        if item["tipo"] == "imagem":
            html += f'<div class="img-container"><img src="{item["path"]}" width="400"></div>'
        
        elif item["tipo"] == "texto":
            b = item["bloco"]
            
            # Reconstrói o texto cru para verificar se o BLOCO INTEIRO é uma referência
            texto_completo = " ".join([span["text"] for line in b["lines"] for span in line["spans"]]).strip()
            
            # --- 1. VERIFICAÇÃO DE REFERÊNCIA (Prioridade Alta) ---
            # Se for identificado como referência, nem tenta procurar alternativas dentro
            is_ref_block = False
            
            # Posição (muito à direita)
            ref_pos = item["x0"] > (col_width * 0.45)
            # Regex (SILVA, L.)
            ref_regex = bool(padrao_ref_strict.match(texto_completo))
            # Keywords
            ref_key = "(adaptado)" in texto_completo.lower() or "disponível em" in texto_completo.lower()
            
            # Só vira referência se não parecer uma alternativa (começar com "A)")
            if (ref_pos or ref_regex or ref_key) and not re.match(r"^\s*[A-E]\)", texto_completo):
                is_ref_block = True

            if is_ref_block:
                html += '<div class="referencia">'
            else:
                # Se não é referência, começa como parágrafo padrão
                html += '<p>'
            
            # Estado atual da tag aberta (para saber o que fechar: </p> ou </div>)
            tag_atual = "p" if not is_ref_block else "ref"

            for line in b["lines"]:
                for span in line["spans"]:
                    txt = span["text"]
                    font = span["font"].lower()
                    
                    # Estilo inline (Negrito/Itálico) original do PDF
                    style = ""
                    if "bold" in font or "black" in font: style += "font-weight:bold;"
                    if "italic" in font: style += "font-style:italic;"
                    
                    # --- DETECÇÃO DE ALTERNATIVA ---
                    # Só procura alternativas se não estivermos num bloco de referência
                    match = re.match(r"^\s*([A-E])[\s\)\.]", txt)
                    
                    if match and not is_ref_block:
                        letra = match.group(1)
                        if letra == proxima_alt:
                            # 1. FECHA A TAG ANTERIOR
                            if tag_atual == "p": html += "</p>"
                            elif tag_atual == "alt": html += "</div>"
                            
                            # 2. ABRE A NOVA TAG DE ALTERNATIVA
                            html += '<div class="alternativa">'
                            
                            # 3. ADICIONA A LETRA EM NEGRITO (Manual)
                            style = style.replace("font-weight:bold;", "")
                            
                            txt_limpo = txt[match.end():] 
                            html += f"<b>{letra})</b> "
                            
                            # Atualiza estado
                            txt = txt_limpo 
                            proxima_alt = chr(ord(proxima_alt) + 1)
                            tag_atual = "alt"

                    # Adiciona o texto processado ao HTML
                    if style:
                        html += f'<span style="{style}">{txt}</span> '
                    else:
                        html += txt + " "

            # --- FECHAMENTO FINAL DO BLOCO ---
            if tag_atual == "p": html += "</p>"
            elif tag_atual == "alt": html += "</div>"
            elif tag_atual == "ref": html += "</div>"

    return html

def processar_pdf(pdf_path):
    doc = fitz.open(pdf_path)
    questoes_coords = [] # Lista temporária só com coordenadas
    
    # Regex para identificar o início da questão
    padrao_q = re.compile(r"^QUEST[ÃA]O\s+(\d+)", re.IGNORECASE)
    
    # Regex para identificar LIXO (Cabeçalhos, Rodapés, Marcas d'água repetitivas)
    padrao_lixo = re.compile(r"(ENEM\d{4}){2,}|CIÊNCIAS DA NATUREZA|CADERNO\s+\d+|LC\s-\s\dº\sday", re.IGNORECASE)

    numero_atual = None
    # Adicionamos 'coluna' para saber se a questão é da esquerda (0) ou direita (1)
    coords_atual = {"page": 0, "y0": 0, "y1": 0, "x0": 0, "x1": 0, "coluna": -1} 
    
    # --- FASE 1: SCANNER DE COORDENADAS (Com Filtro de Lixo) ---
    for pg_idx, page in enumerate(doc):
        width = page.rect.width
        center_x = width / 2
        
        # Margens de segurança
        SAFE_Y_MIN = 50
        SAFE_Y_MAX = 780 
        
        blocks = page.get_text("dict")["blocks"]
        
        col_e = []
        col_d = []
        
        for b in blocks:
            if "lines" not in b: continue
            
            # 1. Filtro Geométrico
            if b["bbox"][1] < SAFE_Y_MIN or b["bbox"][3] > SAFE_Y_MAX:
                continue
            
            # 2. Filtro de Conteúdo (Remove Lixo)
            texto_bloco = " ".join([s["text"] for l in b["lines"] for s in l["spans"]]).strip()
            if padrao_lixo.search(texto_bloco):
                continue
                
            # Classifica coluna
            if b["bbox"][0] < center_x:
                col_e.append(b)
            else:
                col_d.append(b)
        
        col_e.sort(key=lambda b: b["bbox"][1])
        col_d.sort(key=lambda b: b["bbox"][1])
        
        scan_order = [(b, 0) for b in col_e] + [(b, 1) for b in col_d]
        
        for b, col_id in scan_order:
            bbox = b["bbox"]
            raw_text = " ".join([s["text"] for l in b["lines"] for s in l["spans"]]).strip()
            match = padrao_q.match(raw_text)
            
            if match:
                # Salva a anterior
                if numero_atual:
                    questoes_coords.append({
                        "numero": numero_atual,
                        "coords": coords_atual
                    })
                
                # Inicia nova
                numero_atual = match.group(1)
                coords_atual = {
                    "page": pg_idx,
                    "y0": bbox[1], 
                    "y1": bbox[3],
                    "x0": bbox[0], 
                    "x1": bbox[2],
                    "coluna": col_id
                }
            else:
                # Expande a atual (apenas se for na mesma coluna)
                if numero_atual and col_id == coords_atual["coluna"]:
                    coords_atual["y1"] = max(coords_atual["y1"], bbox[3])
                    coords_atual["x0"] = min(coords_atual["x0"], bbox[0])
                    coords_atual["x1"] = max(coords_atual["x1"], bbox[2])

    # Salva a última do arquivo
    if numero_atual:
        questoes_coords.append({"numero": numero_atual, "coords": coords_atual})
        
    # --- FASE 2: GERAÇÃO DE CONTEÚDO (HTML) ---
    # (Esta parte estava faltando na resposta anterior!)
    dados_finais = []
    for q in questoes_coords:
        # Extrai textos e imagens da área delimitada
        items, col_w = analisar_conteudo_misto(doc, q["coords"]["page"], 
                                               (q["coords"]["x0"], q["coords"]["y0"], 
                                                q["coords"]["x1"], q["coords"]["y1"]), 
                                               f"q{q['numero']}")
        
        # Gera o HTML formatado
        html_body = gerar_html_final(items, col_w)
        html_full = f'<div class="titulo-q">QUESTÃO {q["numero"]}</div>' + html_body
        
        dados_finais.append({
            "numero": q["numero"],
            "html": html_full, # A chave 'html' que estava faltando
            "coords": q["coords"]
        })
        
    return doc, dados_finais

# --- APP PRINCIPAL ---
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ENEM STUDIO V5 - Edição Definitiva")
        self.setGeometry(100, 100, 1600, 900)
        
        limpar_pastas()
        self.doc = None
        self.questoes = []
        self.idx = 0
        self.dados_salvos = []

        # UI
        central = QWidget()
        layout = QHBoxLayout(central)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # Esuqerda: PDF View
        self.viewer = VisualizadorPro()
        self.viewer.setStyleSheet("background: #333; border: none;")
        splitter.addWidget(self.viewer)
        
        # Direita: Editor + Controles
        right_panel = QWidget()
        r_layout = QVBoxLayout(right_panel)
        
        self.btn_load = QPushButton("📂 CARREGAR PDF")
        self.btn_load.clicked.connect(self.load_pdf)
        self.btn_load.setStyleSheet("padding: 12px; background: #0078D7; color: white; font-weight: bold;")
        
        self.editor = QTextEdit()
        self.editor.setStyleSheet("background: white; padding: 20px;")
        
        # Botoes Navegação
        nav_bar = QHBoxLayout()
        self.btn_skip = QPushButton("Pular")
        self.btn_skip.clicked.connect(self.next_q)
        self.btn_save = QPushButton("💾 SALVAR")
        self.btn_save.clicked.connect(self.save_q)
        self.btn_save.setStyleSheet("background: #2E7D32; color: white; font-weight: bold; padding: 10px;")
        
        nav_bar.addWidget(self.btn_skip)
        nav_bar.addWidget(self.btn_save)
        
        r_layout.addWidget(self.btn_load)
        r_layout.addWidget(self.editor)
        r_layout.addLayout(nav_bar)
        
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)
        
        layout.addWidget(splitter)
        self.setCentralWidget(central)

    def load_pdf(self):
        fname, _ = QFileDialog.getOpenFileName(self, "Abrir PDF", "", "PDF (*.pdf)")
        if fname:
            try:
                self.doc, self.questoes = processar_pdf(fname)
                self.idx = 0
                self.load_current()
                self.btn_load.setText(f"PDF Carregado ({len(self.questoes)} questões)")
                self.btn_load.setEnabled(False)
            except Exception as e:
                QMessageBox.critical(self, "Erro", str(e))

    def load_current(self):
        if self.idx < len(self.questoes):
            q = self.questoes[self.idx]
            
            # 1. Texto
            self.editor.setHtml(q["html"])
            
            # 2. Imagem (Recorte PDF)
            coords = q["coords"]
            page = self.doc[coords["page"]]
            rect = fitz.Rect(0, coords["y0"] - 30, page.rect.width, coords["y1"] + 30)
            
            # Zoom alto para visualização
            mat = fitz.Matrix(ZOOM_RENDER_PDF, ZOOM_RENDER_PDF) 
            pix = page.get_pixmap(matrix=mat, clip=rect)
            
            img = QImage.fromData(pix.tobytes("ppm"))
            self.viewer.carregar_imagem(QPixmap.fromImage(img))
            self.setWindowTitle(f"Editando: Questão {q['numero']}")
        else:
            QMessageBox.information(self, "Fim", "Processamento Finalizado!")
            self.close()

    def save_q(self):
        q = self.questoes[self.idx]
        # Salva imagem full do recorte
        nome_full = f"q{q['numero']}_full.png"
        self.viewer._pixmap_item.pixmap().save(os.path.join(PASTA_SAIDA, nome_full))
        
        self.dados_salvos.append({
            "id": q["numero"],
            "html": self.editor.toHtml(),
            "texto_puro": self.editor.toPlainText(),
            "img_referencia": nome_full
        })
        
        with open(os.path.join(PASTA_SAIDA, "banco.json"), "w", encoding="utf-8") as f:
            json.dump(self.dados_salvos, f, ensure_ascii=False, indent=4)
            
        self.next_q()

    def next_q(self):
        self.idx += 1
        self.load_current()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    font = QFont("Segoe UI", 10)
    app.setFont(font)
    win = MainWindow()
    win.showMaximized()
    sys.exit(app.exec())