import sys
import os
import re

# --- CONFIGURAÇÃO UTF-8 ---
try:
    if sys.stdout.encoding.lower() != 'utf-8':
        sys.stdout.reconfigure(encoding='utf-8')
except Exception: pass
# --------------------------

import fitz  # PyMuPDF
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QPushButton, QLabel, QFileDialog, 
                             QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
                             QGraphicsRectItem, QMessageBox, QListWidget, QProgressBar,
                             QSpinBox, QGroupBox, QFormLayout, QSplitter, QGraphicsItem)
from PyQt6.QtCore import Qt, QRectF, QTimer, QPointF
from PyQt6.QtGui import QPixmap, QImage, QPen, QColor, QBrush, QPainter, QCursor

# --- CONSTANTES ---
ZOOM_RENDER = 2.0 
PASTA_SAIDA = "BANCO_QUESTOES_V19"
HANDLE_SIZE = 8      # Tamanho visual do quadradinho
SENSITIVITY = 12     # Área invisível de clique (px) para conforto
# ------------------

class RetanguloQuestao(QGraphicsRectItem):
    # Estados de interação
    STATE_IDLE = 0
    STATE_MOVING = 1
    STATE_RESIZING_TL = 2 # Top-Left
    STATE_RESIZING_T  = 3 # Top
    STATE_RESIZING_TR = 4 # Top-Right
    STATE_RESIZING_R  = 5 # Right
    STATE_RESIZING_BR = 6 # Bottom-Right
    STATE_RESIZING_B  = 7 # Bottom
    STATE_RESIZING_BL = 8 # Bottom-Left
    STATE_RESIZING_L  = 9 # Left

    def __init__(self, rect, numero_q, parent_scene):
        super().__init__(rect)
        self.numero_q = numero_q
        self.scene_ref = parent_scene
        
        # Configurações visuais base
        self.setPen(QPen(Qt.GlobalColor.transparent)) # Desenhamos a borda manualmente no paint
        self.setBrush(QBrush(QColor(0, 120, 255, 20)))
        
        # Habilita Hover (Fundamental para mudar o cursor sem clicar)
        self.setAcceptHoverEvents(True)
        self.setFlags(QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable | 
                      QGraphicsRectItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        
        self.state = self.STATE_IDLE
        self.click_pos = QPointF()
        self.initial_rect = QRectF()

    def hoverMoveEvent(self, event):
        # Detecta onde o mouse está para mudar o cursor (Feedback Visual)
        if self.isSelected() or True: # Sempre ativo
            pos = event.pos()
            rect = self.rect()
            margin = SENSITIVITY
            
            left = abs(pos.x() - rect.left()) < margin
            right = abs(pos.x() - rect.right()) < margin
            top = abs(pos.y() - rect.top()) < margin
            bottom = abs(pos.y() - rect.bottom()) < margin
            
            # Lógica de Cursor (Estilo Windows)
            if top and left: self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif bottom and right: self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif top and right: self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif bottom and left: self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif top or bottom: self.setCursor(Qt.CursorShape.SizeVerCursor)
            elif left or right: self.setCursor(Qt.CursorShape.SizeHorCursor)
            else: self.setCursor(Qt.CursorShape.SizeAllCursor) # Cruz de mover
            
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.pos()
            rect = self.rect()
            margin = SENSITIVITY
            
            # Determina qual ação o usuário quer fazer baseado na posição do clique
            left = abs(pos.x() - rect.left()) < margin
            right = abs(pos.x() - rect.right()) < margin
            top = abs(pos.y() - rect.top()) < margin
            bottom = abs(pos.y() - rect.bottom()) < margin
            
            self.click_pos = event.scenePos()
            self.initial_rect = self.rect()
            
            if top and left: self.state = self.STATE_RESIZING_TL
            elif top and right: self.state = self.STATE_RESIZING_TR
            elif bottom and left: self.state = self.STATE_RESIZING_BL
            elif bottom and right: self.state = self.STATE_RESIZING_BR
            elif top: self.state = self.STATE_RESIZING_T
            elif bottom: self.state = self.STATE_RESIZING_B
            elif left: self.state = self.STATE_RESIZING_L
            elif right: self.state = self.STATE_RESIZING_R
            else: self.state = self.STATE_MOVING
            
            self.setSelected(True)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.state == self.STATE_IDLE:
            super().mouseMoveEvent(event)
            return

        # Calcula o deslocamento do mouse
        current_pos = event.scenePos()
        diff = current_pos - self.click_pos
        r = QRectF(self.initial_rect)
        
        # Aplica a lógica dependendo do estado (Mover ou Redimensionar)
        if self.state == self.STATE_MOVING:
            self.setPos(self.pos() + diff)
            self.click_pos = current_pos # Reset para movimento suave
            return

        # Lógica de Redimensionamento
        if self.state == self.STATE_RESIZING_TL:
            r.setTopLeft(r.topLeft() + diff)
        elif self.state == self.STATE_RESIZING_TR:
            r.setTopRight(r.topRight() + diff)
        elif self.state == self.STATE_RESIZING_BL:
            r.setBottomLeft(r.bottomLeft() + diff)
        elif self.state == self.STATE_RESIZING_BR:
            r.setBottomRight(r.bottomRight() + diff)
        elif self.state == self.STATE_RESIZING_T:
            r.setTop(r.top() + diff.y())
        elif self.state == self.STATE_RESIZING_B:
            r.setBottom(r.bottom() + diff.y())
        elif self.state == self.STATE_RESIZING_L:
            r.setLeft(r.left() + diff.x())
        elif self.state == self.STATE_RESIZING_R:
            r.setRight(r.right() + diff.x())
            
        # Normaliza para evitar retângulos negativos
        self.setRect(r.normalized())

    def mouseReleaseEvent(self, event):
        self.state = self.STATE_IDLE
        super().mouseReleaseEvent(event)

    def paint(self, painter, option, widget):
        # Desenho Customizado (Borda + Alças)
        rect = self.rect()
        
        # 1. Borda Azul Principal
        pen = QPen(QColor(0, 120, 255), 2)
        painter.setPen(pen)
        painter.setBrush(self.brush())
        painter.drawRect(rect)
        
        # 2. Desenhar Alças (Handles) nos cantos e meios se estiver selecionado ou mouse em cima
        if self.isSelected() or self.acceptHoverEvents():
            painter.setPen(QPen(QColor(0, 120, 255), 1))
            painter.setBrush(QBrush(Qt.GlobalColor.white))
            
            hs = HANDLE_SIZE
            # Coordenadas das alças
            handles = [
                rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight(), # Cantos
                QPointF(rect.center().x(), rect.top()), # Topo Meio
                QPointF(rect.center().x(), rect.bottom()), # Fundo Meio
                QPointF(rect.left(), rect.center().y()), # Esq Meio
                QPointF(rect.right(), rect.center().y()) # Dir Meio
            ]
            
            for pt in handles:
                # Centraliza o quadrado da alça no ponto
                painter.drawRect(QRectF(pt.x() - hs/2, pt.y() - hs/2, hs, hs))

class CenaDeCorte(QGraphicsScene):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_rect = None
        self.start_point = None
        self.is_selecting = False
        self.questoes_detectadas = [] 

    def limpar_tudo(self):
        items = [i for i in self.items() if isinstance(i, RetanguloQuestao)]
        for i in items: self.removeItem(i)
        self.questoes_detectadas = []

    def adicionar_retangulo(self, x, y, w, h, texto_label):
        rect_f = QRectF(x, y, w, h)
        item = RetanguloQuestao(rect_f, texto_label, self)
        self.addItem(item)
        self.questoes_detectadas.append(item)
        return item

    # --- SELEÇÃO MANUAL (SHIFT + ARRASTAR) ---
    def mousePressEvent(self, event):
        # Remove com botão direito
        if event.button() == Qt.MouseButton.RightButton:
            item = self.itemAt(event.scenePos(), self.views()[0].transform())
            if isinstance(item, RetanguloQuestao):
                self.removeItem(item)
                if item in self.questoes_detectadas: self.questoes_detectadas.remove(item)
            super().mousePressEvent(event)
            return

        # Cria novo com Shift + Esquerdo
        if event.button() == Qt.MouseButton.LeftButton and event.modifiers() == Qt.KeyboardModifier.ShiftModifier:
             self.start_point = event.scenePos()
             self.is_selecting = True
             self.current_rect = QGraphicsRectItem(QRectF(self.start_point, self.start_point))
             self.current_rect.setPen(QPen(Qt.GlobalColor.green, 2))
             self.addItem(self.current_rect)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.is_selecting and self.current_rect:
            rect = QRectF(self.start_point, event.scenePos()).normalized()
            self.current_rect.setRect(rect)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.is_selecting:
            self.is_selecting = False
            if self.current_rect:
                final_rect = self.current_rect.rect()
                self.removeItem(self.current_rect)
                self.current_rect = None
                self.adicionar_retangulo(final_rect.x(), final_rect.y(), final_rect.width(), final_rect.height(), "Manual")
        super().mouseReleaseEvent(event)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ENEM SLICER V19 - WINDOWS UX EDITION")
        self.setGeometry(50, 50, 1600, 950)
        
        self.pdf_doc = None
        self.page_num = 0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.page_width_pdf = 0
        self.page_height_pdf = 0
        
        self.timer_update = QTimer()
        self.timer_update.setSingleShot(True)
        self.timer_update.timeout.connect(self.rodar_deteccao)

        # --- UI ---
        main_widget = QWidget()
        layout = QHBoxLayout(main_widget)
        
        # ESQUERDA
        left_container = QWidget()
        left_layout = QVBoxLayout(left_container)
        
        toolbar = QHBoxLayout()
        btn_open = QPushButton("📂 1. ABRIR PDF")
        btn_open.clicked.connect(self.abrir_pdf)
        btn_open.setStyleSheet("background: #222; color: white; padding: 8px; font-weight: bold;")
        
        btn_save = QPushButton("💾 3. SALVAR TUDO")
        btn_save.clicked.connect(self.salvar_tudo)
        btn_save.setStyleSheet("background-color: #107C10; color: white; padding: 8px; font-weight: bold;")
        
        toolbar.addWidget(btn_open)
        toolbar.addWidget(btn_save)
        
        nav_bar = QHBoxLayout()
        btn_prev = QPushButton("<< Página Anterior")
        btn_next = QPushButton("Próxima Página >>")
        btn_prev.clicked.connect(lambda: self.mudar_pagina(-1))
        btn_next.clicked.connect(lambda: self.mudar_pagina(1))
        self.lbl_info = QLabel("...")
        nav_bar.addWidget(btn_prev)
        nav_bar.addWidget(self.lbl_info)
        nav_bar.addWidget(btn_next)
        
        self.scene = CenaDeCorte()
        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.view.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        # Importante: Deixar o RubberBand desligado por padrão para não conflitar com o movimento das caixas
        self.view.setDragMode(QGraphicsView.DragMode.NoDrag) 
        
        left_layout.addLayout(toolbar)
        left_layout.addLayout(nav_bar)
        left_layout.addWidget(self.view)
        
        # DIREITA (PAINEL)
        right_container = QWidget()
        right_container.setFixedWidth(400)
        right_layout = QVBoxLayout(right_container)
        
        # GRUPO 1: LIMITES
        grp_limites = QGroupBox("2. Ajustes Automáticos (Base)")
        layout_limites = QFormLayout()
        
        self.spin_top = self.criar_spinbox(-50, 100, 2, " px")
        layout_limites.addRow("Margem Topo:", self.spin_top)
        
        self.spin_bot = self.criar_spinbox(-50, 100, 5, " px")
        layout_limites.addRow("Margem Fundo:", self.spin_bot)
        
        self.spin_pad_left = self.criar_spinbox(-50, 50, 0, " px")
        layout_limites.addRow("Recuo Esq:", self.spin_pad_left)
        
        self.spin_pad_right = self.criar_spinbox(-50, 50, 0, " px")
        layout_limites.addRow("Recuo Dir:", self.spin_pad_right)
        
        grp_limites.setLayout(layout_limites)
        
        # GRUPO 2: CORREÇÃO GLOBAL
        grp_geo = QGroupBox("Correção Global")
        layout_geo = QFormLayout()
        
        self.spin_offset_y = self.criar_spinbox(-200, 200, 0, " px")
        layout_geo.addRow("Deslocamento Y:", self.spin_offset_y)
        
        self.spin_col_adj = self.criar_spinbox(-100, 100, 0, " px")
        layout_geo.addRow("Centro Coluna:", self.spin_col_adj)
        
        self.spin_footer_ign = self.criar_spinbox(0, 300, 40, " px")
        layout_geo.addRow("Ignorar Rodapé:", self.spin_footer_ign)
        
        grp_geo.setLayout(layout_geo)
        
        # Botões
        btn_reapply = QPushButton("🔄 RESETAR / REAPLICAR AUTO")
        btn_reapply.clicked.connect(self.rodar_deteccao)
        btn_reapply.setStyleSheet("background-color: #0078D7; color: white; padding: 10px; font-weight: bold;")
        
        lbl_tip = QLabel("DICA: Arraste o centro para mover.\nArraste bordas/cantos para redimensionar.\nSHIFT + Clique para criar manual.")
        lbl_tip.setStyleSheet("color: #666; font-size: 11px; margin-top: 10px;")
        
        self.list_widget = QListWidget()
        
        right_layout.addWidget(grp_limites)
        right_layout.addWidget(grp_geo)
        right_layout.addWidget(btn_reapply)
        right_layout.addWidget(lbl_tip)
        right_layout.addWidget(QLabel("Lista:"))
        right_layout.addWidget(self.list_widget)
        
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left_container)
        splitter.addWidget(right_container)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        
        layout.addWidget(splitter)
        self.setCentralWidget(main_widget)
        
        if not os.path.exists(PASTA_SAIDA): os.makedirs(PASTA_SAIDA)

    def criar_spinbox(self, min_val, max_val, default, suffix):
        sb = QSpinBox()
        sb.setRange(min_val, max_val)
        sb.setValue(default)
        sb.setSuffix(suffix)
        sb.valueChanged.connect(self.schedule_update)
        return sb

    def abrir_pdf(self):
        f, _ = QFileDialog.getOpenFileName(self, "PDF", "", "PDF (*.pdf)")
        if f:
            try:
                self.pdf_doc = fitz.open(f)
                self.page_num = 0
                self.carregar_pagina()
            except Exception as e:
                QMessageBox.critical(self, "Erro", f"Erro: {e}")

    def mudar_pagina(self, delta):
        if not self.pdf_doc: return
        n = self.page_num + delta
        if 0 <= n < len(self.pdf_doc):
            self.page_num = n
            self.carregar_pagina()

    def carregar_pagina(self):
        self.scene.clear()
        self.list_widget.clear()
        
        try:
            page = self.pdf_doc[self.page_num]
            self.offset_x = page.cropbox.x0
            self.offset_y = page.cropbox.y0
            self.page_width_pdf = page.cropbox.width
            self.page_height_pdf = page.cropbox.height
            
            mat = fitz.Matrix(ZOOM_RENDER, ZOOM_RENDER)
            pix = page.get_pixmap(matrix=mat)
            img_data = pix.tobytes("ppm")
            qimg = QImage.fromData(img_data)
            
            # Adiciona imagem de fundo (Não selecionável)
            bg = QGraphicsPixmapItem(QPixmap.fromImage(qimg))
            bg.setAcceptHoverEvents(False)
            bg.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable, False)
            self.scene.addItem(bg)
            
            self.scene.setSceneRect(0, 0, pix.width, pix.height)
            self.lbl_info.setText(f"Página {self.page_num+1}")
            
            self.rodar_deteccao()
            
        except Exception as e:
            print(f"Erro: {e}")

    def schedule_update(self):
        self.timer_update.start(300)

    def rodar_deteccao(self):
        if not self.pdf_doc: return
        self.scene.limpar_tudo()
        self.list_widget.clear()
        
        page = self.pdf_doc[self.page_num]
        
        # Parâmetros
        p_top = self.spin_top.value()
        p_bot = self.spin_bot.value()
        p_left = self.spin_pad_left.value()
        p_right = self.spin_pad_right.value()
        p_offset_y = self.spin_offset_y.value()
        p_col_adj = self.spin_col_adj.value()
        p_footer_ign = self.spin_footer_ign.value()
        
        page_dict = page.get_text("dict")
        blocks = page_dict["blocks"]
        drawings = page.get_drawings()
        
        meio_pagina = (self.page_width_pdf / 2) + self.offset_x + p_col_adj
        limit_page_y = self.page_height_pdf + self.offset_y - p_footer_ign
        
        # 1. Headers
        headers = []
        for b in blocks:
            if b["type"] == 0: 
                for line in b["lines"]:
                    for span in line["spans"]:
                        txt = span["text"].strip()
                        if re.match(r"(QUEST[ÃA]O)\s+\d+", txt, re.IGNORECASE):
                            bbox = span["bbox"]
                            cx = (bbox[0] + bbox[2]) / 2
                            col = "esq" if cx < meio_pagina else "dir"
                            headers.append({
                                "y_bot": bbox[3], 
                                "y_top": bbox[1],
                                "col": col,
                                "text": txt
                            })
        headers.sort(key=lambda x: x["y_top"])
        
        # 2. Processamento
        for i, h in enumerate(headers):
            zone_start = h["y_bot"] + p_offset_y
            
            zone_limit = limit_page_y
            for prox in headers:
                if prox["col"] == h["col"] and prox["y_top"] > h["y_top"]:
                    prox_top_corrigido = prox["y_top"] + p_offset_y
                    zone_limit = prox_top_corrigido - 5
                    break
            
            max_y = zone_start + 10 
            
            for b in blocks:
                bbox = b["bbox"]
                bx = (bbox[0] + bbox[2]) / 2
                bcol = "esq" if bx < meio_pagina else "dir"
                if bcol == h["col"]:
                    b_top = bbox[1] + p_offset_y
                    b_bot = bbox[3] + p_offset_y
                    if b_top >= (zone_start - 5) and b_bot <= (zone_limit + 10):
                        if b_bot > max_y: max_y = b_bot

            for d in drawings:
                dr = d["rect"]
                dx = (dr.x0 + dr.x1) / 2
                dcol = "esq" if dx < meio_pagina else "dir"
                if dcol == h["col"]:
                    d_top = dr.y0 + p_offset_y
                    d_bot = dr.y1 + p_offset_y
                    h_vec = d_bot - d_top
                    if h_vec > 800: continue 
                    if d_top >= (zone_start - 5) and d_bot <= (zone_limit + 10):
                        if d_bot > max_y: max_y = d_bot

            y_final_top = zone_start + p_top
            y_final_bot = min(max_y + p_bot, zone_limit)
            height = y_final_bot - y_final_top
            if height < 20: height = 20
            
            if h["col"] == "esq":
                pos_x = self.offset_x + 20 + p_left
                width = ((self.page_width_pdf / 2) - 30) - p_left + p_right
            else:
                pos_x = self.offset_x + (self.page_width_pdf / 2) + 10 + p_left
                width = ((self.page_width_pdf / 2) - 30) - p_left + p_right
            
            sx = (pos_x - self.offset_x) * ZOOM_RENDER
            sy = (y_final_top - self.offset_y) * ZOOM_RENDER
            sw = width * ZOOM_RENDER
            sh = height * ZOOM_RENDER
            
            self.scene.adicionar_retangulo(sx, sy, sw, sh, h["text"])
            self.list_widget.addItem(h["text"])

    def salvar_tudo(self):
        count = 0
        for item in self.scene.questoes_detectadas:
            try:
                # Normaliza retângulo para garantir w > 0 e h > 0
                r = item.rect().normalized()
                
                # Adiciona a posição do item na cena (caso tenha sido movido)
                scene_pos = item.pos()
                final_x = r.x() + scene_pos.x()
                final_y = r.y() + scene_pos.y()
                
                pdf_x = (final_x / ZOOM_RENDER) + self.offset_x
                pdf_y = (final_y / ZOOM_RENDER) + self.offset_y
                pdf_w = r.width() / ZOOM_RENDER
                pdf_h = r.height() / ZOOM_RENDER
                
                rect_crop = fitz.Rect(pdf_x, pdf_y, pdf_x + pdf_w, pdf_y + pdf_h)
                label = item.numero_q.replace(" ", "_") if hasattr(item, 'numero_q') else "Manual"
                
                new_doc = fitz.open()
                new_doc.insert_pdf(self.pdf_doc, from_page=self.page_num, to_page=self.page_num)
                new_doc[0].set_cropbox(rect_crop)
                
                base = os.path.splitext(os.path.basename(self.pdf_doc.name))[0]
                path = os.path.join(PASTA_SAIDA, f"{base}_{label}.pdf")
                new_doc.save(path)
                new_doc.close()
                count += 1
            except Exception as e: print(f"Erro salvar: {e}")
        
        QMessageBox.information(self, "Sucesso", f"{count} questões salvas!")

if __name__ == "__main__":
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
    app = QApplication(sys.argv)
    win = MainWindow()
    win.showMaximized()
    sys.exit(app.exec())