"""Inspect and transform PDFs in a separate, resource-limited process."""
import json
import os
import re
import resource
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

from pypdf import PdfReader, PdfWriter

MAX_BYTES = 40 * 1024 * 1024
MAX_PAGES = 500
MAX_OUTPUT_BYTES = 120 * 1024 * 1024
MAX_INDEX_CHARACTERS = 600_000


def reader(stream):
    if stream.read(5) != b"%PDF-":
        raise ValueError("请选择有效的 PDF 文件。")
    stream.seek(0)
    pdf = PdfReader(stream)
    if pdf.is_encrypted:
        raise ValueError("暂不支持加密 PDF。")
    if not 1 <= len(pdf.pages) <= MAX_PAGES:
        raise ValueError(f"每份 PDF 必须包含 1 至 {MAX_PAGES} 页。")
    return pdf


def rasterize(source, page, target):
    subprocess.run(["pdftoppm", "-f", str(page), "-l", str(page), "-singlefile",
                    "-scale-to", "2200", "-hide-annotations", "-png", source, str(target)],
                   check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def recognize(source, page, directory, language):
    name = directory / "ocr-image"
    image = name.with_suffix(".png")
    try:
        rasterize(source, page, name)
        result = subprocess.run(["tesseract", str(image), "stdout", "-l", language, "--psm", "3"],
                                check=True, timeout=12, capture_output=True, text=True,
                                env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        return result.stdout
    except subprocess.TimeoutExpired as error:
        raise ValueError("OCR 单页处理超时，请拆分文档或降低扫描分辨率。") from error
    except (OSError, subprocess.CalledProcessError) as error:
        raise ValueError("OCR 无法识别此页，请检查文件及服务器语言包。") from error
    finally:
        image.unlink(missing_ok=True)


def extract_pages(pdf, indexes, recognize_page=None, normalize=True, progress=None):
    pages = []
    total = 0
    for done, index in enumerate(indexes, 1):
        page = pdf.pages[index]
        text = (page.extract_text() or "").strip()
        if not text and recognize_page is not None:
            text = recognize_page(index + 1).strip()
        if normalize:
            text = re.sub(r"\s+", " ", text).strip()
        total += len(text)
        if total > MAX_INDEX_CHARACTERS:
            raise ValueError("正文超过 60 万字符，请先拆分文档。")
        if text:
            pages.append({"page_number": index + 1, "content": text})
        if progress:
            progress(done)
    if not pages:
        raise ValueError("没有提取到正文。扫描件可尝试 OCR。")
    return pages


def write_text(pages, target, markdown=False):
    marker = "## " if markdown else ""
    content = "\n\n".join(f"{marker}第 {page['page_number']} 页\n\n{page['content']}" for page in pages)
    target.write_text(content + "\n", encoding="utf-8")


def process(job):
    with ExitStack() as stack:
        readers = [reader(stack.enter_context(open(path, "rb"))) for path in job["sources"]]
        operation = job["operation"]
        if operation == "inspect":
            return len(readers[0].pages)
        source = readers[0]
        work = Path(job["output"])

        def progress(done):
            # Keep progress side-channel writes bounded for large documents.
            total = len(source.pages)
            if done != total and (done - 1) % max(1, total // 25):
                return
            update = work / ".progress.tmp"
            update.write_text(json.dumps({"completed": done, "total": total}), encoding="utf-8")
            update.replace(work / ".progress")

        if operation == "index":
            pages = extract_pages(source, range(len(source.pages)), progress=progress)
            return {"pages": pages, "processed_pages": len(source.pages)}
        if operation == "ocr":
            recognized = 0

            def recognize_page(number):
                nonlocal recognized
                text = recognize(job["sources"][0], number, work, job["language"])
                recognized += 1
                return text

            pages = extract_pages(source, range(len(source.pages)), recognize_page, progress=progress)
            write_text(pages, work / "0.txt")
            return {"pages": pages, "processed_pages": len(source.pages), "ocr_pages": recognized}
        if operation == "png":
            rasterize(job["sources"][0], job["groups"][0][0] + 1, Path(job["output"]) / "0")
            return {"output_pages": [1]}
        if operation in ("text", "markdown"):
            pages = extract_pages(source, job["groups"][0], normalize=False)
            extension = "md" if operation == "markdown" else "txt"
            write_text(pages, Path(job["output"]) / f"0.{extension}", markdown=operation == "markdown")
            return {"processed_pages": len(job["groups"][0]), "text_pages": len(pages)}

        selected = job["groups"]
        total_bytes = 0
        output_pages = []
        for position, group in enumerate(selected if operation == "split" else [None]):
            writer = PdfWriter()
            try:
                if operation == "merge":
                    for pdf in readers:
                        for page in pdf.pages:
                            writer.add_page(page, excluded_keys=("/Annots", "/AA"))
                else:
                    pages = group if group is not None else selected[0]
                    rotation = set(pages)
                    indices = range(len(source.pages)) if operation == "rotate" else pages
                    for index in indices:
                        page = writer.add_page(source.pages[index], excluded_keys=("/Annots", "/AA"))
                        if operation == "rotate" and index in rotation:
                            page.rotate(job["angle"])
                output_pages.append(len(writer.pages))
                output = work / f"{position}.pdf"
                writer.write(output)
                total_bytes += output.stat().st_size
                if total_bytes > MAX_OUTPUT_BYTES:
                    raise ValueError("处理产物超出 120 MB 限制。")
            finally:
                writer.close()
        return {"output_pages": output_pages}


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT_BYTES,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (19, 20))
    try:
        result = {"result": process(json.load(sys.stdin))}
    except ValueError as error:
        # Only expose application validation messages.
        result = {"error": str(error) if type(error) is ValueError and str(error).endswith("。")
                  else "PDF 文件损坏或无法处理。"}
    except Exception:
        result = {"error": "PDF 文件损坏或无法处理。"}
    print(json.dumps(result))
