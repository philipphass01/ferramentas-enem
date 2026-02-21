import sys
import os

# --- CORREÇÃO DE ACENTUAÇÃO E EMOJIS (Windows) ---
# Força o terminal a usar UTF-8 para aceitar acentos e emojis
try:
    if sys.stdout.encoding.lower() != 'utf-8':
        sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass # Se falhar, segue a vida (evita travar em ambientes estranhos)
# -------------------------------------------------

import fitz  # PyMuPDF
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QPushButton, QLabel, QFileDialog, 
                             QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
                             QGraphicsRectItem, QMessageBox)
from PyQt6.QtCore import Qt, QRectF, pyqtSignal
from PyQt6.QtGui import QPixmap, QImage, QPen, QColor, QBrush, QPainter

# --- CONSTANTES ---
ZOOM_RENDER = 2.0  # Fator de qualidade (2.0 = Alta Resolução)
PASTA_SAIDA = "BANCO_QUESTOES_ENEM_FINAL"
# ------------------

class CenaDeCorte(QGraphicsScene):
    areaSelected = pyqtSignal(QRectF)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.start_point = None
        self.current_rect = None
        self.is_selecting = False
        
        # Caneta Vermelha Estável (Cosmetic = espessura visual fixa)
        self.pen = QPen(QColor(255, 0, 0), 2)
        self.pen.setCosmetic(True)
        self.brush = QBrush(QColor(255, 0, 0, 40))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.start_point = event.scenePos()
            self.is_selecting = True
            
            if self.current_rect:
                self.removeItem(self.current_rect)
                self.current_rect = None
            
            self.current_rect = QGraphicsRectItem(QRectF(self.start_point, self.start_point))
            self.current_rect.setPen(self.pen)
            self.current_rect.setBrush(self.brush)
            self.addItem(self.current_rect)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.is_selecting and self.current_rect:
            current_point = event.scenePos()
            rect = QRectF(self.start_point, current_point).normalized()
            self.current_rect.setRect(rect)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.is_selecting and event.button() == Qt.MouseButton.LeftButton:
            self.is_selecting = False
            if self.current_rect:
                self.areaSelected.emit(self.current_rect.rect())
        super().mouseReleaseEvent(event)


class Visualizador(QGraphicsView):
    def __init__(self, scene):
        super().__init__(scene)
        # Otimização de renderização
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setBackgroundBrush(QBrush(QColor(50, 50, 50)))

    def wheelEvent(self, event):
        if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            zoom_in = event.angleDelta().y() > 0
            factor = 1.25 if zoom_in else 0.8
            self.scale(factor, factor)
        else:
            super().wheelEvent(event)
            
    def toggle_mode(self, drawing_mode):
        if drawing_mode:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.setCursor(Qt.CursorShape.ArrowCursor)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ENEM CUTTER - Versão Final UTF-8")
        self.setGeometry(100, 100, 1200, 800)
        
        self.pdf_doc = None
        self.page_num = 0
        self.filepath = ""
        self.q_count = 1
        
        # Variáveis de correção de offset (Iniciam zeradas)
        self.offset_x = 0.0
        self.offset_y = 0.0

        # UI Layout
        main_widget = QWidget()
        layout = QVBoxLayout(main_widget)
        
        # Top Bar
        top_bar = QHBoxLayout()
        btn_open = QPushButton("📂 ABRIR PDF")
        btn_open.setStyleSheet("background-color: #0078d4; color: white; font-weight: bold; padding: 8px;")
        btn_open.clicked.connect(self.abrir_pdf)
        
        self.lbl_info = QLabel("Aguardando PDF...")
        self.lbl_info.setStyleSheet("font-size: 14px; margin-left: 10px;")
        
        btn_prev = QPushButton("◀ Anterior")
        btn_next = QPushButton("Próxima ▶")
        btn_prev.setFixedWidth(100)
        btn_next.setFixedWidth(100)
        btn_prev.clicked.connect(lambda: self.mudar_pagina(-1))
        btn_next.clicked.connect(lambda: self.mudar_pagina(1))
        
        top_bar.addWidget(btn_open)
        top_bar.addWidget(btn_prev)
        top_bar.addWidget(btn_next)
        top_bar.addWidget(self.lbl_info)
        top_bar.addStretch()
        layout.addLayout(top_bar)
        
        # Área Visual
        self.scene = CenaDeCorte()
        self.scene.areaSelected.connect(self.processar_corte)
        self.view = Visualizador(self.scene)
        layout.addWidget(self.view)
        
        self.setCentralWidget(main_widget)
        
        if not os.path.exists(PASTA_SAIDA): os.makedirs(PASTA_SAIDA)

    def abrir_pdf(self):
        f, _ = QFileDialog.getOpenFileName(self, "Abrir", "", "PDF (*.pdf)")
        if f:
            self.filepath = f
            try:
                self.pdf_doc = fitz.open(f)
                self.page_num = 0
                self.q_count = 1
                self.carregar_pagina()
                self.view.toggle_mode(True)
            except Exception as e:
                msg = f"Erro ao abrir PDF: {e}"
                print(msg)
                QMessageBox.critical(self, "Erro", msg)

    def mudar_pagina(self, delta):
        if not self.pdf_doc: return
        new_p = self.page_num + delta
        if 0 <= new_p < len(self.pdf_doc):
            self.page_num = new_p
            self.carregar_pagina()

    def carregar_pagina(self):
        self.scene.clear()
        self.scene.current_rect = None
        
        try:
            page = self.pdf_doc[self.page_num]
            
            # --- CORREÇÃO DE OFFSET (CRUCIAL) ---
            self.offset_x = page.cropbox.x0
            self.offset_y = page.cropbox.y0
            
            # Debug com acentuação corrigida
            print(f"Página {self.page_num + 1} carregada. Offset: X={self.offset_x:.2f}, Y={self.offset_y:.2f}")
            
            # Renderização
            mat = fitz.Matrix(ZOOM_RENDER, ZOOM_RENDER)
            pix = page.get_pixmap(matrix=mat)
            
            # Conversão segura para Qt
            img_data = pix.tobytes("ppm")
            qimg = QImage.fromData(img_data)
            pixmap = QPixmap.fromImage(qimg)
            
            self.scene.addItem(QGraphicsPixmapItem(pixmap))
            self.scene.setSceneRect(0, 0, pixmap.width(), pixmap.height())
            
            self.lbl_info.setText(f"Pág {self.page_num + 1} | Offset: ({self.offset_x:.1f}, {self.offset_y:.1f})")
        
        except Exception as e:
            print(f"Erro ao renderizar página: {e}")

    def processar_corte(self, rect_scene):
        if not self.pdf_doc: return
        
        if rect_scene.width() < 10 or rect_scene.height() < 10: return

        try:
            # 1. Desfaz Zoom
            pdf_w = rect_scene.width() / ZOOM_RENDER
            pdf_h = rect_scene.height() / ZOOM_RENDER
            
            # 2. Posição relativa
            rel_x = rect_scene.x() / ZOOM_RENDER
            rel_y = rect_scene.y() / ZOOM_RENDER
            
            # 3. Soma Offset
            final_x = rel_x + self.offset_x
            final_y = rel_y + self.offset_y
            
            rect_final = fitz.Rect(final_x, final_y, final_x + pdf_w, final_y + pdf_h)
            
            self.salvar_corte(rect_final)
            
        except Exception as e:
            print(f"Erro no cálculo do corte: {e}")
            QMessageBox.warning(self, "Erro de Cálculo", str(e))

    def salvar_corte(self, rect):
        try:
            new_doc = fitz.open()
            new_doc.insert_pdf(self.pdf_doc, from_page=self.page_num, to_page=self.page_num)
            page = new_doc[0]
            
            page.set_cropbox(rect)
            
            base = os.path.splitext(os.path.basename(self.filepath))[0]
            nome = f"{base}_Q{self.q_count:03d}.pdf"
            path = os.path.join(PASTA_SAIDA, nome)
            
            new_doc.save(path)
            new_doc.close()
            
            self.q_count += 1
            
            # Print com emoji e acentos funcionando!
            print(f"✅ Sucesso! Arquivo salvo em: {nome}")
            
            self.lbl_info.setText(f"SALVO! Último: Q{self.q_count-1}")
            
        except Exception as e:
            error_msg = f"Não foi possível salvar o arquivo.\nErro: {e}"
            print(error_msg)
            QMessageBox.critical(self, "Erro ao Salvar", error_msg)

if __name__ == "__main__":
    # DPI Fix para Windows
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "0"
    os.environ["QT_SCALE_FACTOR"] = "1"
    
    app = QApplication(sys.argv)
    win = MainWindow()
    win.showMaximized()
    sys.exit(app.exec())