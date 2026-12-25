"""Bounded PDF subprocess. Output is length-prefixed text followed by a flattened PDF."""
import resource
import sys

resource.setrlimit(resource.RLIMIT_CPU, (12, 13))
if sys.platform == 'linux':
    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2,) * 2)

import pymupdf


def filter_resume(raw):
    if not raw.startswith(b'%PDF-'):
        raise ValueError()
    with pymupdf.open(stream=raw, filetype='pdf') as source, pymupdf.open() as clean:
        if not source.is_pdf or source.needs_pass or not 1 <= len(source) <= 30:
            raise ValueError()
        if source.embfile_count() or source.xref_length() > 20000:
            raise ValueError()
        for xref in range(1, source.xref_length()):
            obj = source.xref_object(xref)
            if any(tag in obj for tag in ('/JavaScript', '/Launch', '/EmbeddedFile', '/RichMedia', '/XFA')):
                raise ValueError()
        pages = []
        for page in source:
            width, height = page.rect.width, page.rect.height
            if not (1 <= width <= 2500 and 1 <= height <= 2500):
                raise ValueError()
            pages.append(page.get_text()[:10000])
            scale = min(2, 1800 / max(width, height))
            image = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            target = clean.new_page(width=width, height=height)
            target.insert_image(target.rect, stream=image.tobytes('jpeg', jpg_quality=86))
        text = ' '.join(' '.join(pages).split())[:10000].encode()
        pdf = clean.tobytes(garbage=4, deflate=True)
        if not text or len(pdf) > 12 * 1024**2:
            raise ValueError()
        return len(text).to_bytes(4, 'big') + text + pdf


if __name__ == '__main__':
    sys.stdout.buffer.write(filter_resume(sys.stdin.buffer.read()))
