from typing import Iterable, cast
from PIL import Image


LENGTH_FIELD_SIZE = 4  # первые 4 байта стеганограммы хранят размер сообщения


def ensure_bmp_24bit(image_path: str):
    """Функция проверки BMP формата"""
    with open(image_path, "rb") as f:
        header = f.read(54)
    if len(header) < 54 or header[0:2] != b"BM":
        raise ValueError("Можно открывать только BMP-файлы.")
    dib_header_size = int.from_bytes(header[14:18], "little")  # размер DIB-заголовка
    bits_per_pixel = int.from_bytes(header[28:30], "little")  # глубина цвета - количество бит на один пиксель
    compression = int.from_bytes(header[30:34], "little")  # значение сжатия
    if dib_header_size < 40:  # проверка современной структуры BMP-заголовка
        raise ValueError("Неподдерживаемый вариант BMP-заголовка.")
    if bits_per_pixel != 24:
        raise ValueError("Поддерживаются только BMP изображения с глубиной цвета 24 бита.")
    if compression != 0:
        raise ValueError("Поддерживаются только несжатые 24-битные BMP изображения.")


def _bytes_to_bits(data: bytes):
    """Функция перевода байтов в последовательность битов"""
    return "".join(format(byte, "08b") for byte in data)


def max_message_bytes(image_path: str):
    """Расчёт максимального размера сообщения в байтах"""
    ensure_bmp_24bit(image_path)
    img = Image.open(image_path)
    w, h = img.size
    return max(0, (w * h * 3) // 8 - LENGTH_FIELD_SIZE)


def encode_to_image(input_path: str, message: str):
    ensure_bmp_24bit(input_path)
    img = Image.open(input_path).convert("RGB")  # приводим к виду RGB
    pixels = list(cast(Iterable[tuple[int, int, int]], img.getdata()))  # все пиксели, представленные тройками
    message_bytes = message.encode("utf-8")
    length_bytes = len(message_bytes).to_bytes(LENGTH_FIELD_SIZE, "big")  # длина сообщения в первых 4 байтах
    full_data = length_bytes + message_bytes  # записываем длину сообщения, затем само сообщение
    bits = _bytes_to_bits(full_data)
    capacity_bits = len(pixels) * 3
    capacity_bytes = capacity_bits // 8 - LENGTH_FIELD_SIZE  # доступная ёмкость без служебных 4 байт длины
    if len(message_bytes) > capacity_bytes:
        raise ValueError(
            f"Сообщение слишком длинное.\n"
            f"Размер сообщения: {len(message_bytes)} байт UTF-8.\n"
            f"Максимально доступно для этого изображения: {capacity_bytes} байт."
        )
    new_pixels = []  # список новых пикселей
    bit_idx = 0
    for r, g, b in pixels:  # последовательно записываем биты данных в каналы RGB
        if bit_idx < len(bits):
            r = (r & 0b11111110) | int(bits[bit_idx])  # обнуляем младший бит и записываем бит данных
            bit_idx += 1
        if bit_idx < len(bits):
            g = (g & 0b11111110) | int(bits[bit_idx])
            bit_idx += 1
        if bit_idx < len(bits):
            b = (b & 0b11111110) | int(bits[bit_idx])
            bit_idx += 1
        new_pixels.append((r, g, b))
    result = Image.new("RGB", img.size)
    result.putdata(new_pixels)
    return result


def encode(input_path: str, message: str, output_path: str):
    """Обёртка для шифрования и сохранения"""
    result = encode_to_image(input_path, message)
    result.save(output_path, "BMP")


def decode(input_path: str):
    """Алгоритм расшифровки"""
    ensure_bmp_24bit(input_path)
    img = Image.open(input_path).convert("RGB")
    pixels = list(cast(Iterable[tuple[int, int, int]], img.getdata()))
    bits = []
    for r, g, b in pixels:  # считываем младшие биты каждого цветового канала
        bits.append(r & 1)
        bits.append(g & 1)
        bits.append(b & 1)
    result_bytes = bytearray()  # массив байтов восстановленных данных
    for i in range(0, len(bits) - 7, 8):
        byte_val = int("".join(str(b) for b in bits[i: i + 8]), 2)  # из битов в байты
        result_bytes.append(byte_val)
        if len(result_bytes) == LENGTH_FIELD_SIZE:
            message_length = int.from_bytes(result_bytes, "big")  # получаем размер скрытого сообщения
            capacity_bytes = len(bits) // 8 - LENGTH_FIELD_SIZE
            if message_length <= 0 or message_length > capacity_bytes:
                raise ValueError(
                    "Скрытое сообщение не найдено."
                )
        if len(result_bytes) >= LENGTH_FIELD_SIZE:
            message_length = int.from_bytes(result_bytes[:LENGTH_FIELD_SIZE], "big")
            if len(result_bytes) >= LENGTH_FIELD_SIZE + message_length:
                message_bytes = result_bytes[LENGTH_FIELD_SIZE:LENGTH_FIELD_SIZE + message_length]
                return message_bytes.decode("utf-8", errors="replace")
    raise ValueError(
        "Скрытое сообщение не найдено.\n"
        "Убедитесь, что изображение содержит стеганограмму, созданную этой программой."
    )
