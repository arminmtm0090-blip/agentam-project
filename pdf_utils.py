from io import BytesIO
from pypdf import PdfReader


def extract_text_from_upload(filename: str, content: bytes) -> str:
    lower_name = (filename or "").lower()
    if lower_name.endswith(".pdf"):
        reader = PdfReader(BytesIO(content))
        pages = []
        for page in reader.pages:
            text = page.extract_text() or ""
            if text.strip():
                pages.append(text.strip())
        return "\n\n".join(pages).strip()
    return content.decode("utf-8", errors="ignore").strip()
