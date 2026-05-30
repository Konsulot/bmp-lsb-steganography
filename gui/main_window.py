import os
import sys
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout,
    QLabel, QTextEdit, QFileDialog,
    QStatusBar, QSplitter, QMessageBox,
    QAction, QToolBar, QSizePolicy
)
from PyQt5.QtGui import QPixmap, QImage, QIcon
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QSize
from core.lsb import encode_to_image, decode, max_message_bytes, ensure_bmp_24bit


def resource_path(relative_path: str):
    """Возвращает путь к ресурсу при обычном запуске и после сборки PyInstaller."""
    base_path = getattr(sys, "_MEIPASS", os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
    return os.path.join(base_path, relative_path)


def app_icon(name: str):
    """Загружает иконку из папки ресурсов."""
    return QIcon(resource_path(os.path.join("resources", "icons", name)))


class WorkerThread(QThread):
    """Поток для шифрования и расшифровки без зависания интерфейса."""
    finished = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, mode, **kwargs):
        super().__init__()
        self.mode = mode
        self.kwargs = kwargs

    def run(self):
        try:
            if self.mode == "encode":
                img = encode_to_image(
                    self.kwargs["input_path"],
                    self.kwargs["message"],
                )
                self.finished.emit(img)
            elif self.mode == "decode":
                msg = decode(self.kwargs["input_path"])
                self.finished.emit(msg)
        except Exception as e:
            self.error.emit(str(e))


class ScaledPixmapLabel(QLabel):
    """Область для отображения изображения с автоматическим масштабированием."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._source = QPixmap()
        self.setAlignment(Qt.AlignCenter)
        self.setText("Нет изображения")
        self.setMinimumSize(80, 80)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setStyleSheet(
            "background: #f7f7f7; border: 1px solid #c9c9c9; "
            "color: #999; font-size: 12px;"
        )

    def sizeHint(self):
        return self.minimumSizeHint()

    def minimumSizeHint(self):
        return self.minimumSize()

    def set_source_pixmap(self, pixmap: QPixmap):
        """Сохраняет исходное изображение и выводит его в виджет."""
        self._source = pixmap
        if pixmap.isNull():
            self.clear()
            self.setText("Нет изображения")
        else:
            self.setText("")
            self._rescale()

    def clear_image(self, text="Нет изображения"):
        """Очищает изображение и показывает текст-заглушку."""
        self._source = QPixmap()
        self.clear()
        self.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self):
        """Подгоняет изображение под текущий размер области просмотра."""
        if self._source.isNull() or self.width() <= 0 or self.height() <= 0:
            return
        target = self.size()
        target.setWidth(max(1, target.width() - 8))
        target.setHeight(max(1, target.height() - 8))
        scaled = self._source.scaled(
            target,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        self.setPixmap(scaled)


class ImagePanel(QWidget):
    """Панель изображения: заголовок, область просмотра и информация о файле."""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self._pixmap = QPixmap()
        self._path = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        title_label = QLabel(title)
        title_label.setFixedHeight(28)
        title_label.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        title_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        title_label.setStyleSheet(
            "font-weight: bold; font-size: 11px; color: #333; "
            "background: #e8e8e8; padding: 3px 8px; border: 1px solid #c9c9c9;"
        )
        layout.addWidget(title_label, 0)
        self.img_label = ScaledPixmapLabel()
        layout.addWidget(self.img_label, 1)
        self.info_label = QLabel("")
        self.info_label.setFixedHeight(24)
        self.info_label.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        self.info_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.info_label.setStyleSheet(
            "font-size: 11px; color: #666; background: transparent; "
            "padding: 2px 4px; border: none;"
        )
        layout.addWidget(self.info_label, 0)

    def set_image(self, path: str):
        """Загружает изображение из файла и выводит информацию о нём."""
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self._pixmap = QPixmap()
            self._path = None
            self.img_label.clear_image("Не удалось загрузить изображение")
            self.info_label.setText("")
            return
        self._pixmap = pixmap
        self._path = path
        self.img_label.set_source_pixmap(pixmap)
        fname = os.path.basename(path)
        w, h = pixmap.width(), pixmap.height()
        self.info_label.setText(f"{fname}  ·  {w} × {h} пикс.")

    def set_pixmap(self, pixmap: QPixmap, label_text: str = ""):
        """Отображает изображение, которое получено программно, а не открыто из файла."""
        self._pixmap = pixmap
        self._path = None
        self.img_label.set_source_pixmap(pixmap)
        self.info_label.setText(label_text)

    def clear(self):
        """Очищает панель изображения."""
        self._pixmap = QPixmap()
        self._path = None
        self.img_label.clear_image("Нет изображения")
        self.info_label.setText("")


class MainWindow(QMainWindow):
    """Главное окно приложения."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("BMP LSB Steganography")
        self.setWindowIcon(app_icon("lock.ico"))
        self.setMinimumSize(900, 520)
        self.resize(1120, 760)
        self._input_path = None
        self._output_image = None
        self._worker = None
        self._capacity_bytes = None
        self._build_toolbar()
        self._build_central()
        self._build_statusbar()
        self._apply_style()

    def _build_toolbar(self):
        """Создаёт верхнюю панель с основными кнопками приложения."""
        tb = QToolBar("Основные действия", self)
        tb.setMovable(False)
        tb.setIconSize(QSize(24, 24))
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(tb)
        # создание действий для кнопок панели инструментов
        self._act_open = QAction(app_icon("open.ico"), "Открыть BMP", self)
        self._act_encode = QAction(app_icon("lock.ico"), "Зашифровать", self)
        self._act_decode = QAction(app_icon("unlock.ico"), "Расшифровать", self)
        self._act_save = QAction(app_icon("save.ico"), "Сохранить BMP", self)
        self._act_clear = QAction(app_icon("clear.ico"), "Очистить", self)
        self._act_help = QAction(app_icon("help.ico"), "Справка", self)
        # привязка кнопок к методам обработки
        self._act_open.triggered.connect(self._open_bmp)
        self._act_encode.triggered.connect(self._encode)
        self._act_decode.triggered.connect(self._decode)
        self._act_save.triggered.connect(self._save_bmp)
        self._act_clear.triggered.connect(self._clear_all)
        self._act_help.triggered.connect(self._show_about)
        # до открытия изображения часть действий недоступна
        self._act_encode.setEnabled(False)
        self._act_decode.setEnabled(False)
        self._act_save.setEnabled(False)
        self._act_clear.setEnabled(False)
        # добавление кнопок на панель инструментов
        tb.addAction(self._act_open)
        tb.addAction(self._act_encode)
        tb.addAction(self._act_decode)
        tb.addAction(self._act_save)
        tb.addAction(self._act_clear)
        tb.addAction(self._act_help)

    def _build_central(self):
        """Создаёт основную область окна: изображения сверху и текстовые поля снизу."""
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(10, 10, 10, 6)
        outer.setSpacing(6)
        # главный вертикальный разделитель: сверху изображения, снизу сообщения
        main_splitter = QSplitter(Qt.Vertical)
        main_splitter.setChildrenCollapsible(False)
        outer.addWidget(main_splitter, 1)
        # верхняя часть: исходное изображение и изображение со стеганограммой
        img_splitter = QSplitter(Qt.Horizontal)
        self._panel_src = ImagePanel("Исходное изображение")
        self._panel_out = ImagePanel("Изображение со стеганограммой")
        img_splitter.addWidget(self._panel_src)
        img_splitter.addWidget(self._panel_out)
        img_splitter.setChildrenCollapsible(False)
        img_splitter.setSizes([560, 560])
        img_splitter.setStretchFactor(0, 1)
        img_splitter.setStretchFactor(1, 1)
        main_splitter.addWidget(img_splitter)
        # нижняя часть: ввод скрытого сообщения и вывод результата расшифровки
        msg_splitter = QSplitter(Qt.Horizontal)
        # левая область: сообщение, которое будет скрыто в изображении
        left_msg = QWidget()
        lm_layout = QVBoxLayout(left_msg)
        lm_layout.setContentsMargins(0, 0, 0, 0)
        lm_layout.setSpacing(2)
        lbl_in = QLabel("Скрытое сообщение (ввод для шифровки)")
        lbl_in.setFixedHeight(24)
        lbl_in.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        lbl_in.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lbl_in.setStyleSheet(
            "font-weight: bold; font-size: 11px; color: #333;"
            "background: #e8e8e8; padding: 3px 8px; border: 1px solid #c9c9c9;"
        )
        self._text_input = QTextEdit()
        self._text_input.setMinimumHeight(80)
        self._text_input.setPlaceholderText("Введите текст для скрытия в изображении…")
        self._text_input.textChanged.connect(self._on_text_changed)
        lm_layout.addWidget(lbl_in, 0)
        lm_layout.addWidget(self._text_input, 1)
        # правая область: текст, извлечённый из стего-изображения
        right_msg = QWidget()
        rm_layout = QVBoxLayout(right_msg)
        rm_layout.setContentsMargins(0, 0, 0, 0)
        rm_layout.setSpacing(2)
        lbl_out = QLabel("Извлечённое сообщение (результат расшифровки)")
        lbl_out.setFixedHeight(24)
        lbl_out.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        lbl_out.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lbl_out.setStyleSheet(
            "font-weight: bold; font-size: 11px; color: #333;"
            "background: #e8e8e8; padding: 3px 8px; border: 1px solid #c9c9c9;"
        )
        self._text_output = QTextEdit()
        self._text_output.setMinimumHeight(80)
        self._text_output.setReadOnly(True)
        self._text_output.setPlaceholderText("Здесь появится расшифрованный текст…")
        rm_layout.addWidget(lbl_out, 0)
        rm_layout.addWidget(self._text_output, 1)
        msg_splitter.addWidget(left_msg)
        msg_splitter.addWidget(right_msg)
        msg_splitter.setChildrenCollapsible(False)
        msg_splitter.setSizes([560, 560])
        msg_splitter.setStretchFactor(0, 1)
        msg_splitter.setStretchFactor(1, 1)
        main_splitter.addWidget(msg_splitter)
        main_splitter.setSizes([520, 190])
        main_splitter.setStretchFactor(0, 4)
        main_splitter.setStretchFactor(1, 1)

    def _build_statusbar(self):
        """Создаёт строку состояния и счётчик размера сообщения."""
        self._status = QStatusBar()
        self.setStatusBar(self._status)
        self._lbl_counter = QLabel("Ввод: 0 симв. · 0 байт UTF-8  |  Ёмкость: —")
        self._lbl_counter.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
        self._lbl_counter.setMinimumWidth(360)
        self._lbl_counter.setStyleSheet("color: #555; padding-left: 12px;")
        self._status.addPermanentWidget(self._lbl_counter)
        self._status.showMessage("Откройте BMP-изображение для начала работы.")

    def _apply_style(self):
        """Задаёт общий стиль интерфейса."""
        self.setStyleSheet("""
            QMainWindow { background: #f6f7fb; }
            QToolBar {
                background: #ffffff;
                border-bottom: 1px solid #d9dce3;
                spacing: 6px;
                padding: 6px 8px;
            }
            QToolBar QToolButton {
                background: #f8f9fc;
                border: 1px solid #c7ccd8;
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 12px;
            }
            QToolBar QToolButton:hover  { background: #d8e8f8; border-color: #88aacc; }
            QToolBar QToolButton:pressed { background: #c0d8f0; }
            QToolBar QToolButton:disabled { color: #aaa; }
            QTextEdit {
                background: white;
                border: 1px solid #bbb;
                font-family: "Courier New", monospace;
                font-size: 12px;
                padding: 4px;
            }
            QStatusBar { background: #ffffff; border-top: 1px solid #d9dce3; font-size: 11px; }
            QSplitter::handle { background: #d9dce3; }
        """)

    def _open_bmp(self):
        """Открывает BMP-файл, проверяет его и обновляет состояние интерфейса."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Открыть BMP-изображение", "",
            "BMP изображения (*.bmp)"
        )
        if not path:
            return
        if not path.lower().endswith(".bmp"):  # быстрая проверка расширения файла
            self._show_warning("Неверный формат файла", "Можно открывать только BMP-файлы.")
            return
        # проверка структуры BMP: 24 бита, без сжатия
        try:
            ensure_bmp_24bit(path)
        except Exception as e:
            self._show_error("Ошибка открытия изображения", str(e))
            return
        # сброс старого результата и отображение нового исходного изображения
        self._input_path = path
        self._output_image = None
        self._panel_src.set_image(path)
        self._panel_out.clear()
        # расчёт доступной ёмкости изображения для скрытого сообщения
        try:
            self._capacity_bytes = max_message_bytes(path)
        except (OSError, ValueError):
            self._capacity_bytes = None
        self._status.showMessage(f"Открыто: {os.path.basename(path)}")
        self._act_encode.setEnabled(True)
        self._act_decode.setEnabled(True)
        self._act_save.setEnabled(False)
        self._act_clear.setEnabled(True)
        self._on_text_changed()

    def _encode(self):
        """Проверяет ввод и запускает шифрование сообщения."""
        if not self._input_path:
            self._show_warning("Нет изображения", "Сначала откройте BMP-файл.")
            return
        message = self._text_input.toPlainText()
        if not message.strip():
            self._show_warning("Нет сообщения", "Введите текст для шифровки.")
            return
        self._set_busy(True)  # на время операции блокируем основные кнопки
        self._status.showMessage("Шифрование…")
        # шифрование выполняется в отдельном потоке, чтобы интерфейс не зависал
        self._worker = WorkerThread(
            mode="encode",
            input_path=self._input_path,
            message=message,
        )
        self._worker.finished.connect(self._on_encode_done)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_encode_done(self, result):
        """Получает результат шифрования и показывает стего-изображение."""
        self._output_image = result
        # преобразование изображения Pillow в QPixmap для вывода в интерфейсе
        img = result.convert("RGB")
        data = img.tobytes("raw", "RGB")
        qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format_RGB888)
        pixmap = QPixmap.fromImage(qimg)
        self._panel_out.set_pixmap(
            pixmap,
            f"Стего-изображение создано  ·  {img.width} × {img.height} пикс.  — нажмите «Сохранить BMP»"
        )
        self._act_save.setEnabled(True)
        self._set_busy(False)
        self._status.showMessage(
            "Шифрование завершено. Нажмите «Сохранить BMP», чтобы сохранить результат."
        )

    def _decode(self):
        """Запускает извлечение скрытого сообщения."""
        if not self._input_path:
            self._show_warning("Нет изображения", "Сначала откройте BMP-файл.")
            return
        self._set_busy(True)
        self._status.showMessage("Расшифровка…")
        # расшифровка выполняется для открытого изображения
        decode_path = self._input_path
        self._worker = WorkerThread(
            mode="decode",
            input_path=decode_path,
        )
        self._worker.finished.connect(self._on_decode_done)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_decode_done(self, message: str):
        """Выводит извлечённое сообщение в поле результата."""
        self._text_output.setPlainText(message)
        self._set_busy(False)
        self._status.showMessage(
            f"Расшифровано успешно. Длина сообщения: {len(message)} символов."
        )

    def _save_bmp(self):
        """Сохраняет созданное стего-изображение в BMP-файл."""
        if self._output_image is None:
            self._show_warning("Нет данных", "Сначала выполните шифровку.")
            return
        # по умолчанию сохраняем рядом с исходным файлом с добавлением _stego
        base, _ = os.path.splitext(self._input_path) if self._input_path else ("stego", "")
        default_out = base + "_stego.bmp"
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Сохранить стего-изображение", default_out,
            "BMP изображения (*.bmp)"
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".bmp"):
            out_path += ".bmp"
        try:
            self._output_image.save(out_path, "BMP")
            self._panel_out.set_image(out_path)
            self._status.showMessage(f"Файл сохранён: {os.path.basename(out_path)}")
            box = QMessageBox(self)
            box.setIconPixmap(app_icon("save.ico").pixmap(48, 48))
            box.setWindowTitle("Сохранение")
            box.setText("BMP изображение успешно сохранено.")
            box.setStandardButtons(QMessageBox.Ok)
            box.exec_()
        except Exception as e:
            self._show_error("Ошибка сохранения", f"Не удалось сохранить файл:\n{e}")

    def _clear_all(self):
        """Сбрасывает состояние приложения."""
        self._input_path = None
        self._output_image = None
        self._capacity_bytes = None
        self._panel_src.clear()
        self._panel_out.clear()
        self._text_input.clear()
        self._text_output.clear()
        self._act_encode.setEnabled(False)
        self._act_decode.setEnabled(False)
        self._act_save.setEnabled(False)
        self._act_clear.setEnabled(False)
        self._status.showMessage("Откройте BMP-изображение для начала работы.")

    def _on_text_changed(self):
        """Обновляет счётчик символов, байтов и доступной ёмкости."""
        text = self._text_input.toPlainText()
        n = len(text.encode("utf-8"))
        if self._capacity_bytes is None:
            capacity_text = "—"
        else:
            capacity_text = f"{self._capacity_bytes} байт"
        self._lbl_counter.setText(
            f"Ввод: {len(text)} симв. · {n} байт UTF-8  |  Ёмкость: {capacity_text}"
        )

    def _on_error(self, msg: str):
        """Показывает ошибку, возникшую во время операции."""
        self._set_busy(False)
        self._status.showMessage("Ошибка.")
        self._show_error("Ошибка выполнения", msg)

    def _show_warning(self, title: str, text: str):
        """Показывает предупреждение пользователю."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(title)
        box.setText(text)
        box.setInformativeText("Проверьте данные и повторите действие.")
        box.setStandardButtons(QMessageBox.Ok)
        box.exec_()

    def _show_error(self, title: str, text: str):
        """Показывает сообщение об ошибке."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Critical)
        box.setWindowTitle(title)
        box.setText(text)
        box.setInformativeText("Операция не выполнена.")
        box.setStandardButtons(QMessageBox.Ok)
        box.exec_()

    def _set_busy(self, busy: bool):
        """Блокирует или разблокирует кнопки во время шифрования и расшифровки."""
        has_image = self._input_path is not None
        has_result = self._output_image is not None
        self._act_open.setEnabled(not busy)
        self._act_encode.setEnabled((not busy) and has_image)
        self._act_decode.setEnabled((not busy) and has_image)
        self._act_save.setEnabled((not busy) and has_result)
        self._act_clear.setEnabled((not busy) and has_image)

    def _show_about(self):
        """Показывает справку по работе с приложением."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle("Справка")
        box.setText("<b>BMP LSB Steganography</b>")
        box.setInformativeText(
            "Программа скрывает текстовые сообщения в 24-bit BMP изображениях методом LSB.\n\n"
            "Порядок работы:\n"
            "1. Откройте BMP-изображение.\n"
            "2. Введите сообщение. Следите за значением «Ёмкость» рядом со счётчиком ввода.\n"
            "3. Нажмите «Зашифровать».\n"
            "4. Сохраните полученное BMP-изображение.\n"
            "5. Для проверки откройте стего-изображение и нажмите «Расшифровать».\n\n"
            "Поддерживается только несжатый 24-bit True Color BMP."
        )
        box.setStandardButtons(QMessageBox.Ok)
        box.exec_()
