import sys
import os
import re
import json
import shutil
import time
import fitz  # PyMuPDF
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QPushButton, QLabel, QFileDialog, 
                             QSplitter, QTextEdit, QMessageBox, QGraphicsView, 
                             QGraphicsScene, QGraphicsPixmapItem, QRubberBand,
                             QSlider, QButtonGroup, QFrame, QToolButton)
from PyQt6.QtCore import Qt, QRect, QSize, QPoint, pyqtSignal
from PyQt6.QtGui import (QPixmap, QImage, QPainter, QFont, QWheelEvent, 
                         QTextCursor, QTextImageFormat, QTextBlockFormat, QTextCharFormat, QColor)

# --- CONFIGURAÇÕES GLOBAIS ---
ZOOM_VIEWER = 2.0      
ZOOM_EXTRACAO = 6.0    
PASTA_SAIDA = "BANCO_QUESTOES_FINAL"
PASTA_IMAGENS = "temp_imgs"

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
os.environ["QT_SCALE_FACTOR"] = "1"

# --- VISUALIZADOR DE PDF (Focado em Recorte) ---
class VisualizadorPro(QGraphicsView):
    recorte_finalizado = pyqtSignal(str) 

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | 
                            QPainter.RenderHint.SmoothPixmapTransform |
                            QPainter.RenderHint.TextAntialiasing)
        self.modo_recorte = False
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.scene_obj = QGraphicsScene(self)
        self.setScene(self.scene_obj)
        self._pixmap_item = None
        self.rubber_band = QRubberBand(QRubberBand.Shape.Rectangle, self)
        self.origin = QPoint()
        self.selecionando = False
        self.current_page_obj = None
        self.current_offset_y = 0

    def definir_modo_recorte(self, ativo: bool):
        self.modo_recorte = ativo
        if ativo:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def carregar_contexto_pagina(self, page_obj, offset_y):
        self.current_page_obj = page_obj
        self.current_offset_y = offset_y

    def carregar_imagem(self, pixmap):
        self.scene_obj.clear()
        self._pixmap_item = QGraphicsPixmapItem(pixmap)
        self.scene_obj.addItem(self._pixmap_item)
        self.scene_obj.setSceneRect(self._pixmap_item.boundingRect())
        self.fitInView(self._pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)

    def mousePressEvent(self, event):
        if self.modo_recorte and self._pixmap_item:
            self.origin = event.pos()
            self.rubber_band.setGeometry(QRect(self.origin, QSize()))
            self.rubber_band.show()
            self.selecionando = True
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.selecionando and self.modo_recorte:
            self.rubber_band.setGeometry(QRect(self.origin, event.pos()).normalized())
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.selecionando and self.modo_recorte:
            self.selecionando = False
            self.processar_selecao(self.rubber_band.geometry())
            self.rubber_band.hide()
        else:
            super().mouseReleaseEvent(event)

    def processar_selecao(self, rect_view):
        if not self.current_page_obj: return
        rect_scene = self.mapToScene(rect_view).boundingRect()
        img_rect = self._pixmap_item.boundingRect()
        rect_final = rect_scene.intersected(img_rect)
        if rect_final.width() < 10 or rect_final.height() < 10: return 

        pdf_x0 = rect_final.x() / ZOOM_VIEWER
        pdf_y0 = (rect_final.y() / ZOOM_VIEWER) + self.current_offset_y
        pdf_x1 = (rect_final.x() + rect_final.width()) / ZOOM_VIEWER
        pdf_y1 = ((rect_final.y() + rect_final.height()) / ZOOM_VIEWER) + self.current_offset_y
        rect_pdf = fitz.Rect(pdf_x0, pdf_y0, pdf_x1, pdf_y1)

        try:
            mat = fitz.Matrix(ZOOM_EXTRACAO, ZOOM_EXTRACAO)
            pix = self.current_page_obj.get_pixmap(matrix=mat, clip=rect_pdf, alpha=True)
            timestamp = int(time.time() * 1000)
            filename = f"recorte_hd_{timestamp}.png"
            filepath = os.path.join(PASTA_IMAGENS, filename)
            pix.save(filepath)
            self.recorte_finalizado.emit(filepath)
        except Exception as e:
            print(f"Erro: {e}")

    def wheelEvent(self, event: QWheelEvent):
        if not self.modo_recorte:
            fator = 1.15
            if event.angleDelta().y() > 0: self.scale(fator, fator)
            else: self.scale(1 / fator, 1 / fator)

# --- MOTOR DE EXTRAÇÃO ---
def limpar_pastas():
    if not os.path.exists(PASTA_SAIDA): os.makedirs(PASTA_SAIDA)
    if not os.path.exists(PASTA_IMAGENS): os.makedirs(PASTA_IMAGENS)

def extrair_imagem_arquivo(doc, xref, questao_id, index):
    try:
        base_image = doc.extract_image(xref)
        with open(os.path.join(PASTA_IMAGENS, f"{questao_id}_img_{index}.{base_image['ext']}"), "wb") as f: 
            f.write(base_image["image"])
        return os.path.abspath(os.path.join(PASTA_IMAGENS, f"{questao_id}_img_{index}.{base_image['ext']}")).replace("\\", "/")
    except: return None

def analisar_conteudo_misto(doc, page_num, bbox_questao, questao_id):
    page = doc[page_num]
    items = [] 
    # Use TEXT_PRESERVE_LIGATURES to help with some char detection if needed
    text_blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_LIGATURES | fitz.TEXT_PRESERVE_WHITESPACE, sort=True)["blocks"]
    q_x0, q_y0, q_x1, q_y1 = bbox_questao
    col_width = (q_x1 - q_x0)
    
    for b in text_blocks:
        if "lines" not in b: continue
        bx0, by0, bx1, by1 = b["bbox"]
        if by0 >= q_y0 - 5 and by1 <= q_y1 + 10:
            if bx0 >= q_x0 - 20 and bx1 <= q_x1 + 20:
                items.append({"tipo": "texto", "y": by0, "bloco": b, "x0": bx0 - q_x0})

    image_list = page.get_images(full=True)
    for i, img in enumerate(image_list):
        xref = img[0]
        try:
            img_bbox = page.get_image_bbox(img)
            iy0, iy1 = img_bbox.y0, img_bbox.y1
            if iy0 >= q_y0 and iy1 <= q_y1:
                if img_bbox.x0 >= q_x0 - 20 and img_bbox.x1 <= q_x1 + 20:
                    path = extrair_imagem_arquivo(doc, xref, questao_id, i)
                    if path: items.append({"tipo": "imagem", "y": iy0, "path": path})
        except: pass

    items.sort(key=lambda x: x["y"])
    return items, col_width

def calcular_padroes_da_linha(spans):
    """
    Define o que é 'Normal' (tamanho e baseline) para uma linha.
    """
    spans_texto = [s for s in spans if re.search(r'[a-zA-Z]', s["text"])]
    if not spans_texto: spans_texto = spans
    spans_uteis = [s for s in spans_texto if s["text"].strip()]
    
    if not spans_uteis: return None, None

    tamanhos = [s["size"] for s in spans_uteis]
    baselines = [s["origin"][1] for s in spans_uteis]

    contagem_tam = {t: tamanhos.count(t) for t in set(tamanhos)}
    max_freq = max(contagem_tam.values())
    candidatos_tam = [t for t, freq in contagem_tam.items() if freq == max_freq]
    tam_padrao = max(candidatos_tam)

    spans_no_tamanho_correto = [s for s in spans_uteis if abs(s["size"] - tam_padrao) < 0.1]
    if spans_no_tamanho_correto:
        bases_filtradas = [s["origin"][1] for s in spans_no_tamanho_correto]
        base_padrao = max(set(bases_filtradas), key=bases_filtradas.count)
    else:
        base_padrao = max(set(baselines), key=baselines.count)

    return tam_padrao, base_padrao

def gerar_html_final(items, col_width):
    html = """
    <style>
        body { font-family: 'Segoe UI', Tahoma, sans-serif; font-size: 14px; line-height: 1.6; color: #222; margin: 0; padding: 10px; }
        p { margin-bottom: 10px; text-align: justify; margin-top: 0; }
        .alternativa { display: block; margin-top: 8px; }
        .referencia { text-align: right; font-size: 11px; color: #555; display: block; margin-top: 5px; }
        .img-block { display: block; text-align: center; margin: 15px 0; }
        .titulo-q { color: #D32F2F; font-size: 18px; font-weight: bold; margin-bottom: 15px; }
        /* Cores removidas, apenas ajuste de posição */
        sub { vertical-align: sub; font-size: smaller; }
        sup { vertical-align: super; font-size: smaller; }
    </style>
    """
    
    proxima_alt = "A"
    padrao_ref_strict = re.compile(r"^[A-ZÁÀÂÃÉÊÍÓÔÕÚÇÑ]{2,}(?:;\s[A-ZÁÀÂÃÉÊÍÓÔÕÚÇÑ]{2,})*,\s[A-Z\.]")

    for item in items:
        if item["tipo"] == "imagem":
            html += f'<div class="img-block"><img src="{item["path"]}" width="400"></div>'
        
        elif item["tipo"] == "texto":
            b = item["bloco"]
            
            # Texto cru apenas para detecção de contexto (Referência vs Corpo)
            texto_cru = " ".join([span["text"] for line in b["lines"] for span in line["spans"]]).strip()
            
            is_ref_block = False
            ref_pos = item["x0"] > (col_width * 0.45)
            ref_regex = bool(padrao_ref_strict.match(texto_cru))
            ref_key = "(adaptado)" in texto_cru.lower() or "disponível em" in texto_cru.lower()
            
            if (ref_pos or ref_regex or ref_key) and not re.match(r"^\s*[A-E]\)", texto_cru):
                is_ref_block = True

            if is_ref_block: html += '<div class="referencia">'
            else: html += '<p>'
            
            tag_atual = "p" if not is_ref_block else "ref"

            for line in b["lines"]:
                spans = line["spans"]
                if not spans: continue

                tam_padrao, base_padrao = calcular_padroes_da_linha(spans)

                # Iteração com índice para olhar o próximo span (espaçamento inteligente)
                for i, span in enumerate(spans):
                    txt = span["text"]
                    font = span["font"].lower()
                    
                    if "ENEM" in txt and "20" in txt and len(txt) < 20: continue
                    if "CADERNO" in txt and "QUESTÕES" in txt: continue

                    style_open = ""
                    style_close = ""
                    
                    if "bold" in font or "black" in font: 
                        style_open += "<b>"
                        style_close = "</b>" + style_close
                    if "italic" in font: 
                        style_open += "<i>"
                        style_close = "</i>" + style_close

                    if tam_padrao is not None:
                        tam_atual = span["size"]
                        base_atual = span["origin"][1]
                        diff_tam = tam_padrao - tam_atual
                        diff_base = base_atual - base_padrao
                        
                        is_sub = False
                        is_sup = False

                        if diff_tam > 0.5: 
                            if diff_base > 1.0: is_sub = True
                            elif diff_base < -1.0: is_sup = True
                        else:
                            if diff_base > 2.5: is_sub = True
                            elif diff_base < -2.5: is_sup = True
                        
                        if is_sub:
                            style_open += "<sub>"
                            style_close = "</sub>" + style_close
                        elif is_sup:
                            style_open += "<sup>"
                            style_close = "</sup>" + style_close

                    txt = txt.replace("\uFFFD", "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

                    match = re.match(r"^\s*([A-E])([\s\)\.])", txt)
                    eh_nova_alternativa = False
                    
                    if match:
                        letra_encontrada = match.group(1)
                        if is_ref_block and letra_encontrada in ["A", "B", "C", "D", "E"]:
                            if tag_atual == "ref":
                                html += "</div>" 
                                is_ref_block = False
                                tag_atual = "p"

                        if letra_encontrada == proxima_alt:
                            eh_titulo = False
                            if letra_encontrada == "A":
                                if len(txt.strip()) > 10 and ")" not in match.group(0):
                                    eh_titulo = True
                            if not eh_titulo:
                                eh_nova_alternativa = True

                    if eh_nova_alternativa:
                        letra = match.group(1)
                        if tag_atual == "p": html += "</p>"
                        elif tag_atual == "alt": html += "</div>"
                        elif tag_atual == "ref": html += "</div>"
                        
                        html += '<div class="alternativa">'
                        
                        # CORREÇÃO V13: Não removemos mais o negrito do style_open.
                        # Isso garante que se o span original era negrito (ex: A) Texto em Negrito),
                        # o texto continua em negrito.
                        
                        txt_limpo = txt[match.end():].strip()
                        # Força o negrito na letra da alternativa
                        html += f"<b>{letra})</b> "
                        txt = txt_limpo 
                        proxima_alt = chr(ord(proxima_alt) + 1)
                        tag_atual = "alt"
                        is_ref_block = False 

                    html += f"{style_open}{txt}{style_close}"

                    # --- LÓGICA DE ESPAÇAMENTO INTELIGENTE (Mantida da V12) ---
                    no_final_space = not txt.endswith(" ")
                    
                    if i < len(spans) - 1:
                        next_span = spans[i+1]
                        no_start_space = not next_span["text"].startswith(" ")
                        
                        if no_final_space and no_start_space:
                            dist = next_span["bbox"][0] - span["bbox"][2]
                            # Limiar: 15% do tamanho da fonte.
                            if dist > (span["size"] * 0.15):
                                html += " "
                    else:
                        if no_final_space:
                            html += " "

            if tag_atual == "p": html += "</p>"
            elif tag_atual == "alt": html += "</div>"
            elif tag_atual == "ref": html += "</div>"

    return html

def processar_pdf(pdf_path):
    doc = fitz.open(pdf_path)
    questoes_coords = [] 
    padrao_q = re.compile(r"^QUEST[ÃA]O\s+(\d+)", re.IGNORECASE)
    padrao_lixo = re.compile(r"(ENEM\d{4}){2,}|CIÊNCIAS DA NATUREZA|CADERNO\s+\d+|LC\s-\s\dº\sday", re.IGNORECASE)
    numero_atual = None
    coords_atual = {"page": 0, "y0": 0, "y1": 0, "x0": 0, "x1": 0, "coluna": -1} 
    
    for pg_idx, page in enumerate(doc):
        width = page.rect.width
        center_x = width / 2
        SAFE_Y_MIN = 50
        SAFE_Y_MAX = 780 
        blocks = page.get_text("dict", sort=True)["blocks"]
        col_e = []
        col_d = []
        for b in blocks:
            if "lines" not in b: continue
            if b["bbox"][1] < SAFE_Y_MIN or b["bbox"][3] > SAFE_Y_MAX: continue
            texto_bloco = " ".join([s["text"] for l in b["lines"] for s in l["spans"]]).strip()
            if padrao_lixo.search(texto_bloco): continue
            if b["bbox"][0] < center_x: col_e.append(b)
            else: col_d.append(b)
        
        col_e.sort(key=lambda b: b["bbox"][1])
        col_d.sort(key=lambda b: b["bbox"][1])
        scan_order = [(b, 0) for b in col_e] + [(b, 1) for b in col_d]
        
        for b, col_id in scan_order:
            bbox = b["bbox"]
            raw_text = " ".join([s["text"] for l in b["lines"] for s in l["spans"]]).strip()
            match = padrao_q.match(raw_text)
            if match:
                if numero_atual: questoes_coords.append({"numero": numero_atual, "coords": coords_atual})
                numero_atual = match.group(1)
                coords_atual = {"page": pg_idx, "y0": bbox[1], "y1": bbox[3], "x0": bbox[0], "x1": bbox[2], "coluna": col_id}
            else:
                if numero_atual and col_id == coords_atual["coluna"]:
                    coords_atual["y1"] = max(coords_atual["y1"], bbox[3])
                    coords_atual["x0"] = min(coords_atual["x0"], bbox[0])
                    coords_atual["x1"] = max(coords_atual["x1"], bbox[2])
    if numero_atual: questoes_coords.append({"numero": numero_atual, "coords": coords_atual})
    dados_finais = []
    for q in questoes_coords:
        items, col_w = analisar_conteudo_misto(doc, q["coords"]["page"], 
                                                (q["coords"]["x0"], q["coords"]["y0"], q["coords"]["x1"], q["coords"]["y1"]), 
                                                f"q{q['numero']}")
        html_body = gerar_html_final(items, col_w)
        html_full = f'<div class="titulo-q">QUESTÃO {q["numero"]}</div>' + html_body
        dados_finais.append({"numero": q["numero"], "html": html_full, "coords": q["coords"]})
    return doc, dados_finais

# --- APP PRINCIPAL ---
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ENEM STUDIO V13 - Format Fix")
        self.setGeometry(100, 100, 1600, 900)
        
        limpar_pastas()
        self.doc = None
        self.questoes = []
        self.idx = 0
        
        caminho_json = os.path.join(PASTA_SAIDA, "banco_novo.json")
        if os.path.exists(caminho_json):
            try:
                with open(caminho_json, "r", encoding="utf-8") as f:
                    self.dados_salvos = json.load(f)
            except:
                self.dados_salvos = []
        else:
            self.dados_salvos = []

        central = QWidget()
        layout = QHBoxLayout(central)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        left_panel = QWidget()
        l_layout = QVBoxLayout(left_panel)
        l_layout.setContentsMargins(0,0,0,0)

        viewer_tools = QHBoxLayout()
        self.btn_pan = QPushButton("✋ Navegar")
        self.btn_pan.setCheckable(True)
        self.btn_pan.setChecked(True)
        self.btn_pan.clicked.connect(lambda: self.toggle_mode("pan"))
        
        self.btn_crop = QPushButton("✂️ Recorte Mágico")
        self.btn_crop.setCheckable(True)
        self.btn_crop.setStyleSheet("color: #d32f2f; font-weight: bold;")
        self.btn_crop.clicked.connect(lambda: self.toggle_mode("crop"))

        viewer_tools.addWidget(self.btn_pan)
        viewer_tools.addWidget(self.btn_crop)

        self.btn_join = QPushButton("🔗 Buscar Continuação")
        self.btn_join.setToolTip("Busca o texto da próxima coluna e adiciona ao editor")
        self.btn_join.setStyleSheet("color: #0078D7; font-weight: bold;")
        self.btn_join.clicked.connect(self.buscar_continuacao_coluna)
        viewer_tools.addWidget(self.btn_join)
        
        self.btn_ver_inicio = QPushButton("👁️ Início")
        self.btn_ver_inicio.setCheckable(True)
        self.btn_ver_inicio.clicked.connect(self.ir_para_inicio)
        self.btn_ver_inicio.setStyleSheet("background: #E3F2FD; color: #000; border: none; padding: 4px;")
        self.btn_ver_inicio.setVisible(False) 

        self.btn_ver_fim = QPushButton("👁️ Fim")
        self.btn_ver_fim.setCheckable(True)
        self.btn_ver_fim.clicked.connect(self.ir_para_fim)
        self.btn_ver_fim.setStyleSheet("background: #E3F2FD; color: #000; border: none; padding: 4px;")
        self.btn_ver_fim.setVisible(False) 
        
        self.grp_view = QButtonGroup(self)
        self.grp_view.addButton(self.btn_ver_inicio)
        self.grp_view.addButton(self.btn_ver_fim)

        viewer_tools.addWidget(self.btn_ver_inicio)
        viewer_tools.addWidget(self.btn_ver_fim)

        viewer_tools.addStretch()

        self.viewer = VisualizadorPro()
        self.viewer.setStyleSheet("background: #444; border: none;")
        self.viewer.recorte_finalizado.connect(self.inserir_recorte_editor) 

        l_layout.addLayout(viewer_tools)
        l_layout.addWidget(self.viewer)
        splitter.addWidget(left_panel)
        
        right_panel = QWidget()
        r_layout = QVBoxLayout(right_panel)
        r_layout.setContentsMargins(0,0,0,0)
        
        self.toolbar_edit = QFrame()
        self.toolbar_edit.setStyleSheet("background: #f8f8f8; border-bottom: 1px solid #ccc; padding: 5px;")
        tb_layout = QHBoxLayout(self.toolbar_edit)
        tb_layout.setSpacing(10)
        
        self.btn_load = QPushButton("📂 Abrir PDF")
        self.btn_load.clicked.connect(self.load_pdf)
        self.btn_load.setStyleSheet("background: #0078D7; color: white; border: none; padding: 6px 12px; border-radius: 4px;")
        
        grp_font = QFrame()
        grp_font.setStyleSheet("border: 1px solid #ddd; border-radius: 4px; background: white;")
        l_font = QHBoxLayout(grp_font)
        l_font.setContentsMargins(2, 2, 2, 2)
        l_font.setSpacing(2)

        self.btn_ref = self.create_tool_btn("Ref", "Transformar em Referência", self.formatar_referencia)
        self.btn_body = self.create_tool_btn("Txt", "Transformar em Texto Corpo", self.formatar_corpo)
        
        l_font.addWidget(self.btn_ref)
        l_font.addWidget(self.btn_body)

        grp_img = QFrame()
        grp_img.setStyleSheet("border: 1px solid #ddd; border-radius: 4px; background: white;")
        l_img = QHBoxLayout(grp_img)
        l_img.setContentsMargins(5, 2, 5, 2)
        
        lbl_img = QLabel("🖼️ Img:")
        self.slider_img = QSlider(Qt.Orientation.Horizontal)
        self.slider_img.setRange(50, 800)
        self.slider_img.setValue(400)
        self.slider_img.setFixedWidth(100)
        self.slider_img.valueChanged.connect(self.redimensionar_imagem_inteligente)
        self.slider_img.setEnabled(False) 
        
        self.lbl_px = QLabel("400px")
        l_img.addWidget(lbl_img)
        l_img.addWidget(self.slider_img)
        l_img.addWidget(self.lbl_px)

        grp_txt = QFrame()
        grp_txt.setStyleSheet("border: 1px solid #ddd; border-radius: 4px; background: white;")
        l_txt = QHBoxLayout(grp_txt)
        l_txt.setContentsMargins(2, 2, 2, 2)
        l_txt.setSpacing(2)

        self.btn_align_left = self.create_tool_btn("L", "Esquerda", lambda: self.editor.setAlignment(Qt.AlignmentFlag.AlignLeft))
        self.btn_align_center = self.create_tool_btn("C", "Centro", lambda: self.editor.setAlignment(Qt.AlignmentFlag.AlignCenter))
        self.btn_align_right = self.create_tool_btn("R", "Direita", lambda: self.editor.setAlignment(Qt.AlignmentFlag.AlignRight))
        self.btn_align_justify = self.create_tool_btn("J", "Justificado", lambda: self.editor.setAlignment(Qt.AlignmentFlag.AlignJustify))
        
        self.btn_sub = self.create_tool_btn("x₂", "Subscrito", self.toggle_subscript)
        self.btn_sup = self.create_tool_btn("x²", "Sobrescrito", self.toggle_superscript)

        l_txt.addWidget(self.btn_align_left)
        l_txt.addWidget(self.btn_align_center)
        l_txt.addWidget(self.btn_align_right)
        l_txt.addWidget(self.btn_align_justify)
        l_txt.addWidget(QLabel("|"))
        l_txt.addWidget(self.btn_sub)
        l_txt.addWidget(self.btn_sup)

        tb_layout.addWidget(self.btn_load)
        tb_layout.addWidget(grp_font) 
        tb_layout.addWidget(grp_img)
        tb_layout.addWidget(grp_txt)
        tb_layout.addStretch()

        self.editor = QTextEdit()
        self.editor.setStyleSheet("background: white; padding: 40px; font-size: 14px; border: none; line-height: 1.6;")
        self.editor.cursorPositionChanged.connect(self.atualizar_estado_toolbar)
        
        nav_bar = QFrame()
        nav_bar.setStyleSheet("background: #e0e0e0; padding: 10px;")
        nav_layout = QHBoxLayout(nav_bar)
        
        self.btn_prev = QPushButton("<< Anterior")
        self.btn_prev.clicked.connect(self.prev_q)
        self.btn_next = QPushButton("Próximo >>")
        self.btn_next.clicked.connect(self.next_q)
        self.btn_save = QPushButton("💾 SALVAR")
        self.btn_save.clicked.connect(self.save_q)
        self.btn_save.setStyleSheet("background: #2E7D32; color: white; font-weight: bold; padding: 8px 20px;")
        
        nav_layout.addWidget(self.btn_prev)
        nav_layout.addWidget(self.btn_next)
        nav_layout.addStretch()
        nav_layout.addWidget(self.btn_save)
        
        r_layout.addWidget(self.toolbar_edit)
        r_layout.addWidget(self.editor)
        r_layout.addWidget(nav_bar)
        
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 3) 
        splitter.setStretchFactor(1, 2)
        
        layout.addWidget(splitter)
        self.setCentralWidget(central)
        
        self.estado_continuacao = None 

    def formatar_referencia(self):
        cursor = self.editor.textCursor()
        blk_fmt = QTextBlockFormat()
        blk_fmt.setAlignment(Qt.AlignmentFlag.AlignRight) 
        blk_fmt.setTopMargin(5)
        blk_fmt.setBottomMargin(10)
        char_fmt = QTextCharFormat()
        char_fmt.setFontPointSize(8.25) 
        char_fmt.setForeground(QColor("#555555")) 
        cursor.mergeBlockFormat(blk_fmt)
        cursor.mergeCharFormat(char_fmt)

    def formatar_corpo(self):
        cursor = self.editor.textCursor()
        blk_fmt = QTextBlockFormat()
        blk_fmt.setAlignment(Qt.AlignmentFlag.AlignJustify) 
        blk_fmt.setTopMargin(0) 
        blk_fmt.setBottomMargin(10) 
        char_fmt = QTextCharFormat()
        char_fmt.setFontPointSize(10.5) 
        char_fmt.setForeground(QColor("#222222")) 
        char_fmt.setFontWeight(QFont.Weight.Normal)
        char_fmt.setFontItalic(False)
        cursor.mergeBlockFormat(blk_fmt)
        cursor.mergeCharFormat(char_fmt)

    def create_tool_btn(self, text, tooltip, func):
        b = QPushButton(text)
        b.setToolTip(tooltip)
        b.setFixedWidth(30)
        b.clicked.connect(func)
        b.setStyleSheet("""
            QPushButton { border: none; padding: 4px; font-weight: bold; color: #444; }
            QPushButton:hover { background: #eee; }
        """)
        return b

    def atualizar_estado_toolbar(self):
        cursor = self.editor.textCursor()
        fmt = cursor.charFormat()
        
        if fmt.isImageFormat():
            img_fmt = fmt.toImageFormat()
            width = int(img_fmt.width())
            if width == 0: width = 400 
            
            self.slider_img.blockSignals(True)
            self.slider_img.setValue(width)
            self.slider_img.blockSignals(False)
            
            self.lbl_px.setText(f"{width}px")
            self.slider_img.setEnabled(True)
            self.slider_img.setStyleSheet("background: #e3f2fd;") 
        else:
            self.slider_img.setEnabled(False)
            self.slider_img.setStyleSheet("background: none;")

        align = fmt.verticalAlignment()
        self.btn_sub.setStyleSheet("background: #ccc;" if align == QTextCharFormat.VerticalAlignment.AlignSubScript else "border: none;")
        self.btn_sup.setStyleSheet("background: #ccc;" if align == QTextCharFormat.VerticalAlignment.AlignSuperScript else "border: none;")

    def redimensionar_imagem_inteligente(self, valor):
        modifiers = QApplication.keyboardModifiers()
        is_ctrl = modifiers == Qt.KeyboardModifier.ControlModifier
        
        cursor = self.editor.textCursor()
        
        if is_ctrl:
            doc = self.editor.document()
            temp_cursor = QTextCursor(doc)
            temp_cursor.movePosition(QTextCursor.MoveOperation.Start)
            
            while not temp_cursor.atEnd():
                temp_cursor.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
                fmt = temp_cursor.charFormat()
                if fmt.isImageFormat():
                    img_fmt = fmt.toImageFormat()
                    img_fmt.setWidth(valor)
                    temp_cursor.setCharFormat(img_fmt)
                temp_cursor.clearSelection()
            
            self.lbl_px.setText(f"Todos: {valor}px")
            
        else:
            fmt = cursor.charFormat()
            if fmt.isImageFormat():
                img_fmt = fmt.toImageFormat()
                img_fmt.setWidth(valor)
                cursor.setCharFormat(img_fmt)
                self.lbl_px.setText(f"{valor}px")

    def toggle_subscript(self):
        cursor = self.editor.textCursor()
        fmt = cursor.charFormat()
        
        # Se JÁ estiver subscrito, volta ao normal e restaura tamanho
        if fmt.verticalAlignment() == QTextCharFormat.VerticalAlignment.AlignSubScript:
            fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignNormal)
            fmt.setFontPointSize(10.5) # Restaura tamanho padrão do corpo
        else:
            # Vira subscrito
            fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignSubScript)
            fmt.setFontPointSize(10) # Reduz um pouco
            
        cursor.setCharFormat(fmt)

    def toggle_superscript(self):
        cursor = self.editor.textCursor()
        fmt = cursor.charFormat()
        
        # Se JÁ estiver sobrescrito, volta ao normal e restaura tamanho
        if fmt.verticalAlignment() == QTextCharFormat.VerticalAlignment.AlignSuperScript:
            fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignNormal)
            fmt.setFontPointSize(10.5) # Restaura tamanho padrão do corpo
        else:
            # Vira sobrescrito
            fmt.setVerticalAlignment(QTextCharFormat.VerticalAlignment.AlignSuperScript)
            fmt.setFontPointSize(10) # Reduz um pouco
            
        cursor.setCharFormat(fmt)

    def buscar_continuacao_coluna(self):
        if not self.questoes: return
        
        q_atual = self.questoes[self.idx]
        coords = q_atual["coords"]
        
        pg_origem = coords["page"]
        col_origem = coords["coluna"] 
        
        if col_origem == 0: 
            pg_destino = pg_origem
            col_destino_index = 1 
        else: 
            pg_destino = pg_origem + 1
            col_destino_index = 0 

        if pg_destino >= len(self.doc):
            QMessageBox.warning(self, "Aviso", "Não há mais páginas.")
            return

        page = self.doc[pg_destino]
        width = page.rect.width
        center_x = width / 2
        blocks = page.get_text("dict", sort=True)["blocks"]
        
        y_limite_inferior = page.rect.height 
        padrao_nova_questao = re.compile(r"^QUEST[ÃA]O\s+\d+", re.IGNORECASE)

        for b in blocks:
            if "lines" not in b: continue
            bx0, by0, bx1, by1 = b["bbox"]
            
            esta_na_esq = bx1 < center_x + 20
            esta_na_dir = bx0 > center_x - 20
            
            if col_destino_index == 0 and not esta_na_esq: continue
            if col_destino_index == 1 and not esta_na_dir: continue

            texto = " ".join([s["text"] for l in b["lines"] for s in l["spans"]]).strip()
            
            if padrao_nova_questao.match(texto):
                y_limite_inferior = by0 
                break

        conteudo_extra = []
        largura_coluna = (width / 2) - 20

        for b in blocks:
            if "lines" not in b: continue
            bx0, by0, bx1, by1 = b["bbox"]
            
            esta_na_esq = bx1 < center_x + 20
            esta_na_dir = bx0 > center_x - 20
            if col_destino_index == 0 and not esta_na_esq: continue
            if col_destino_index == 1 and not esta_na_dir: continue
            
            if by0 >= y_limite_inferior - 5: continue

            offset_x = center_x if col_destino_index == 1 else 0
            conteudo_extra.append({
                "tipo": "texto", 
                "bloco": b, 
                "x0": bx0 - offset_x, 
                "y": by0
            })

        image_list = page.get_images(full=True)
        for i, img in enumerate(image_list):
            xref = img[0]
            try:
                img_bbox = page.get_image_bbox(img)
                img_na_esq = img_bbox.x1 < center_x + 20
                img_na_dir = img_bbox.x0 > center_x - 20
                if col_destino_index == 0 and not img_na_esq: continue
                if col_destino_index == 1 and not img_na_dir: continue
                
                if img_bbox.y0 >= y_limite_inferior - 10: continue
                
                path = extrair_imagem_arquivo(self.doc, xref, f"ext_p{pg_destino}_c{col_destino_index}", i)
                if path:
                    conteudo_extra.append({"tipo": "imagem", "y": img_bbox.y0, "path": path})
            except: pass

        conteudo_extra.sort(key=lambda x: x["y"])

        if conteudo_extra:
            html_novo = gerar_html_final(conteudo_extra, largura_coluna)
            
            cursor = self.editor.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertHtml("<br>" + html_novo)
            
            sb = self.editor.verticalScrollBar()
            sb.setValue(sb.maximum())
            
            self.estado_continuacao = {
                "page_idx": pg_destino,
                "y": conteudo_extra[0]['y']
            }
            
            self.btn_ver_inicio.setVisible(True)
            self.btn_ver_fim.setVisible(True)
            
            self.btn_ver_fim.setChecked(True)
            self.ir_para_fim()
            
        else:
            QMessageBox.information(self, "Info", "Nada encontrado na área de continuação.")

    def ir_para_inicio(self):
        if 0 <= self.idx < len(self.questoes):
            q = self.questoes[self.idx]
            coords = q["coords"]
            page = self.doc[coords["page"]]
            
            rect = fitz.Rect(0, coords["y0"] - 50, page.rect.width, coords["y1"] + 50)
            
            self.viewer.carregar_contexto_pagina(page, rect.y0)
            mat = fitz.Matrix(ZOOM_VIEWER, ZOOM_VIEWER)
            pix = page.get_pixmap(matrix=mat, clip=rect)
            img = QImage.fromData(pix.tobytes("ppm"))
            self.viewer.carregar_imagem(QPixmap.fromImage(img))
            
            self.btn_ver_inicio.setStyleSheet("background: #2196F3; color: white; font-weight: bold;")
            self.btn_ver_fim.setStyleSheet("background: #E3F2FD; color: black;")

    def ir_para_fim(self):
        if self.estado_continuacao:
            pg_idx = self.estado_continuacao["page_idx"]
            y_pos = self.estado_continuacao["y"]
            page = self.doc[pg_idx]
            
            rect = fitz.Rect(0, y_pos - 50, page.rect.width, page.rect.height)
            
            self.viewer.carregar_contexto_pagina(page, rect.y0)
            mat = fitz.Matrix(ZOOM_VIEWER, ZOOM_VIEWER)
            pix = page.get_pixmap(matrix=mat, clip=rect)
            img = QImage.fromData(pix.tobytes("ppm"))
            self.viewer.carregar_imagem(QPixmap.fromImage(img))

            self.btn_ver_fim.setStyleSheet("background: #2196F3; color: white; font-weight: bold;")
            self.btn_ver_inicio.setStyleSheet("background: #E3F2FD; color: black;")

    def toggle_mode(self, mode):
        if mode == "pan":
            self.btn_pan.setChecked(True)
            self.btn_crop.setChecked(False)
            self.viewer.definir_modo_recorte(False)
        else:
            self.btn_pan.setChecked(False)
            self.btn_crop.setChecked(True)
            self.viewer.definir_modo_recorte(True)

    def inserir_recorte_editor(self, path_imagem):
        path_abs = os.path.abspath(path_imagem).replace("\\", "/")
        cursor = self.editor.textCursor()
        cursor.insertHtml(f'<br><img src="{path_abs}" width="400" /><br>')
        self.toggle_mode("pan") 

    def load_pdf(self):
        fname, _ = QFileDialog.getOpenFileName(self, "Abrir PDF", "", "PDF (*.pdf)")
        if fname:
            try:
                self.doc, self.questoes = processar_pdf(fname)
                self.idx = 0
                self.load_current()
                self.btn_load.setText(f"PDF ({len(self.questoes)} Qs)")
                self.btn_load.setEnabled(False)
            except Exception as e:
                QMessageBox.critical(self, "Erro", str(e))

    def load_current(self):
        self.btn_ver_inicio.setVisible(False)
        self.btn_ver_fim.setVisible(False)
        self.estado_continuacao = None

        if 0 <= self.idx < len(self.questoes):
            q = self.questoes[self.idx]
            self.editor.setHtml(q["html"])
            
            coords = q["coords"]
            page = self.doc[coords["page"]]
            rect = fitz.Rect(0, coords["y0"] - 50, page.rect.width, coords["y1"] + 50)
            
            self.viewer.carregar_contexto_pagina(page, rect.y0)
            mat = fitz.Matrix(ZOOM_VIEWER, ZOOM_VIEWER)
            pix = page.get_pixmap(matrix=mat, clip=rect)
            img = QImage.fromData(pix.tobytes("ppm"))
            self.viewer.carregar_imagem(QPixmap.fromImage(img))
            
            self.setWindowTitle(f"Editando: Questão {q['numero']}")
        else:
            QMessageBox.information(self, "Info", "Fim da lista.")

    def save_q(self):
        q = self.questoes[self.idx]
        novo_dado = {
            "id": q["numero"],
            "conteudo": self.editor.toHtml()
        }
        
        encontrado = False
        for i, item in enumerate(self.dados_salvos):
            if item["id"] == q["numero"]:
                self.dados_salvos[i] = novo_dado 
                encontrado = True
                break
        
        if not encontrado:
            self.dados_salvos.append(novo_dado) 
            
        with open(os.path.join(PASTA_SAIDA, "banco_novo.json"), "w", encoding="utf-8") as f:
            json.dump(self.dados_salvos, f, ensure_ascii=False, indent=4)
        
        self.btn_save.setText("✔ Salvo!")
        QApplication.processEvents()
        time.sleep(0.5)
        self.btn_save.setText("💾 SALVAR")
        
        self.next_q()

    def next_q(self):
        if self.idx < len(self.questoes) - 1:
            self.idx += 1
            self.load_current()

    def prev_q(self):
        if self.idx > 0:
            self.idx -= 1
            self.load_current()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    font = QFont("Segoe UI", 10)
    app.setFont(font)
    win = MainWindow()
    win.showMaximized()
    sys.exit(app.exec())