"""Adjuntos del chat: lectura, límites de seguridad y extracción de texto.

Separado de main.py para que el archivo principal quede en la API y el chat.
Nada de aquí lee la base de datos ni la configuración del modelo.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PureWindowsPath

from fastapi import HTTPException, UploadFile

from naming import marker_pattern

@dataclass
class ChatAttachment:
    name: str
    media_type: str
    text: str = ""
    image_data: bytes | None = None


MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENT_COUNT = 5
MAX_ATTACHMENT_TEXT_CHARS = 20000
MAX_CHAT_FILE_CONTEXT_CHARS = 60000
MAX_CHAT_HISTORY_FILE_CONTEXT_CHARS = 60000
FILE_CONTEXT_PATTERN = re.compile(
    rf"(<!-- {marker_pattern('FILE_CONTEXT')} -->\n)(.*?)(\n<!-- /{marker_pattern('FILE_CONTEXT')} -->)",
    re.DOTALL,
)


def _limit_chat_attachment_context(
    history: list[dict[str, str]],
) -> tuple[list[dict[str, str]], bool]:
    limited_history = [dict(message) for message in history]
    remaining_chars = MAX_CHAT_HISTORY_FILE_CONTEXT_CHARS
    truncated = False

    for message in reversed(limited_history):
        content = message["content"]
        match = FILE_CONTEXT_PATTERN.search(content)
        if match is None:
            continue

        file_context = match.group(2)
        if len(file_context) <= remaining_chars:
            remaining_chars -= len(file_context)
            continue

        truncated = True
        retained_chars = remaining_chars
        omitted_chars = len(file_context) - retained_chars
        retained_context = file_context[:retained_chars]
        omission_note = (
            f"\n[Se omitieron {omitted_chars} caracteres de adjuntos "
            "antiguos para limitar el contexto.]"
        )
        replacement = (
            f"{match.group(1)}{retained_context}{omission_note}{match.group(3)}"
        )
        message["content"] = (
            f"{content[:match.start()]}{replacement}{content[match.end():]}"
        )
        remaining_chars = 0

    return limited_history, truncated


def _check_archive_limits(data: bytes, filename: str) -> None:
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            expanded_size = sum(member.file_size for member in members)
    except zipfile.BadZipFile as error:
        raise HTTPException(
            status_code=400,
            detail=f"El archivo «{filename}» no es un documento válido.",
        ) from error

    if len(members) > 1000 or expanded_size > 40 * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"El archivo «{filename}» contiene demasiados datos para procesarlo.",
        )


def _extract_text_attachment(
    name: str, data: bytes, max_chars: int = MAX_ATTACHMENT_TEXT_CHARS
) -> ChatAttachment:
    extension = Path(name).suffix.lower()
    if extension == ".pdf":
        from pypdf.errors import PdfReadError
        from pypdf import PdfReader

        if not data.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=400,
                detail=f"El archivo «{name}» no tiene una cabecera PDF válida.",
            )
        try:
            reader = PdfReader(BytesIO(data), strict=False)
        except (PdfReadError, EOFError) as error:
            raise HTTPException(
                status_code=400,
                detail=f"No se pudo leer el PDF «{name}».",
            ) from error
        if reader.is_encrypted:
            raise HTTPException(
                status_code=400,
                detail=f"El PDF «{name}» está protegido con contraseña.",
            )
        text = "\n".join(
            page.extract_text() or ""
            for page in reader.pages[:150]
        )
        if not text.strip():
            raise HTTPException(
                status_code=415,
                detail=f"No se pudo extraer texto del PDF «{name}»; los PDF escaneados requieren OCR.",
            )
    elif extension == ".docx":
        from docx import Document

        _check_archive_limits(data, name)
        document = Document(BytesIO(data))
        paragraphs = [paragraph.text for paragraph in document.paragraphs]
        paragraphs.extend(
            cell.text
            for table in document.tables
            for row in table.rows
            for cell in row.cells
        )
        text = "\n".join(paragraph for paragraph in paragraphs if paragraph)
    elif extension in {".xlsx", ".xlsm"}:
        from openpyxl import load_workbook

        _check_archive_limits(data, name)
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
        lines: list[str] = []
        for sheet in workbook.worksheets:
            lines.append(f"[Hoja: {sheet.title}]")
            for row in sheet.iter_rows(values_only=True):
                values = [str(value) for value in row if value is not None]
                if values:
                    lines.append("\t".join(values))
                if sum(map(len, lines)) >= max_chars:
                    break
            if sum(map(len, lines)) >= max_chars:
                break
        text = "\n".join(lines)
        workbook.close()
    elif extension == ".pptx":
        from pptx import Presentation

        _check_archive_limits(data, name)
        presentation = Presentation(BytesIO(data))
        text = "\n".join(
            shape.text
            for slide in presentation.slides
            for shape in slide.shapes
            if shape.has_text_frame and shape.text.strip()
        )
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise HTTPException(
                status_code=415,
                detail=(
                    f"El archivo «{name}» no es texto UTF-8 ni un formato compatible. "
                    "Se admiten PDF, DOCX, XLSX, PPTX, imágenes PNG/JPG/WEBP y archivos de texto."
                ),
            ) from error
        if "\0" in text:
            raise HTTPException(
                status_code=415,
                detail=f"El archivo «{name}» es binario y no se puede interpretar como texto.",
            )

    if not text.strip():
        raise HTTPException(
            status_code=415,
            detail=f"No se encontró texto legible en «{name}».",
        )
    if len(text) > max_chars:
        text = text[:max_chars] + "\n[Contenido truncado por longitud.]"
    return ChatAttachment(name=name, media_type="text/plain", text=text)


async def _read_chat_attachments(files: list[UploadFile]) -> list[ChatAttachment]:
    if len(files) > MAX_ATTACHMENT_COUNT:
        raise HTTPException(
            status_code=413,
            detail=f"Puedes adjuntar hasta {MAX_ATTACHMENT_COUNT} archivos por mensaje.",
        )

    attachments: list[ChatAttachment] = []
    total_bytes = 0
    image_signatures = {
        ".png": (b"\x89PNG\r\n\x1a\n", "image/png"),
        ".jpg": (b"\xff\xd8\xff", "image/jpeg"),
        ".jpeg": (b"\xff\xd8\xff", "image/jpeg"),
        ".webp": (b"RIFF", "image/webp"),
    }

    for uploaded_file in files:
        name = PureWindowsPath(
            (uploaded_file.filename or "").replace("/", "\\")
        ).name
        if not name or name in {".", ".."}:
            raise HTTPException(status_code=400, detail="Nombre de archivo no válido.")

        data = await uploaded_file.read(MAX_ATTACHMENT_BYTES + 1)
        total_bytes += len(data)
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"«{name}» supera el límite de 10 MB.",
            )
        if total_bytes > 20 * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail="El total de archivos adjuntos no puede superar 20 MB.",
            )

        extension = Path(name).suffix.lower()
        if extension in image_signatures:
            signature, media_type = image_signatures[extension]
            if not data.startswith(signature) or (
                extension == ".webp" and data[8:12] != b"WEBP"
            ):
                raise HTTPException(
                    status_code=400,
                    detail=f"El contenido de «{name}» no coincide con su formato de imagen.",
                )
            attachments.append(
                ChatAttachment(name=name, media_type=media_type, image_data=data)
            )
        else:
            attachments.append(_extract_text_attachment(name, data))

    return attachments
