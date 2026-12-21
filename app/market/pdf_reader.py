# TradeSphere — извлечение текста из PDF
import PyPDF2

MAX_LENGTH = 15000


def extract_text_from_pdf(file_path: str) -> str:
    """Извлекает текст из PDF-файла."""
    text_parts = []
    with open(file_path, "rb") as f:
        reader = PyPDF2.PdfReader(f)
        for page in reader.pages:
            try:
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)
            except Exception:
                continue

    text = "\n".join(text_parts).strip()
    if not text:
        raise ValueError("Текст не найден, попробуйте другой файл")
    if len(text) > MAX_LENGTH:
        text = text[:MAX_LENGTH]
    return text
