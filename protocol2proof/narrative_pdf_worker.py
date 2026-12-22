"""Private bounded process for selectable PDF text; run by narrative.intake."""
import io
import json
import sys


def main() -> int:
    try:
        import resource
        # PDF decoding needs a separate process: checking the extracted string
        # after decompression alone cannot bound the parser's peak resources.
        resource.setrlimit(resource.RLIMIT_AS, (384 << 20, 384 << 20))
        resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
        from pypdf import PdfReader

        data = sys.stdin.buffer.read((8 << 20) + 1)
        if len(data) > 8 << 20:
            return 2
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 256:
            return 2
        result = []
        total = 0
        for page in reader.pages:
            value = page.extract_text()
            total += len(value)
            if total > 512_000:
                return 2
            result.append(value)
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=True).encode("ascii"))
        return 0
    except ImportError:
        return 3
    except Exception:
        # Never print the input, file paths, PDF exceptions or passwords.
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
