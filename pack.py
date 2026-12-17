#!/usr/bin/env python3
"""
pack.py — собирает все файлы папки в один .txt со структурой:
    # ROOT: /абсолютный/путь/к/папке

    ==== отн_путь/файл.py ====
    <содержимое>
"""
import argparse
from pathlib import Path

DEFAULT_EXCLUDE = {
    '.git', '.svn', '.hg',
    'node_modules', '__pycache__', '.mypy_cache', '.pytest_cache',
    'venv', '.venv', 'env', '.env',
    'dist', 'build', 'target', 'bin', 'obj',
    '.idea', '.vscode',
}


def pack(folder: Path, output: Path, extensions: set[str] | None,
         exclude: set[str], skip_binary: bool = True) -> None:
    folder = folder.resolve()
    files = []
    for p in folder.rglob('*'):
        if not p.is_file():
            continue
        if any(part in exclude for part in p.relative_to(folder).parts):
            continue
        if extensions and p.suffix.lower() not in extensions:
            continue
        files.append(p)

    files.sort(key=lambda p: p.relative_to(folder).as_posix())

    with output.open('w', encoding='utf-8', newline='\n') as out:
        out.write(f"# ROOT: {folder}\n")
        for p in files:
            rel = p.relative_to(folder).as_posix()
            try:
                text = p.read_text(encoding='utf-8')
            except UnicodeDecodeError:
                if skip_binary:
                    out.write(f"\n==== {rel} [BINARY SKIPPED] ====\n")
                continue
            out.write(f"\n==== {rel} ====\n")
            out.write(text if text.endswith('\n') else text + '\n')


def main() -> None:
    ap = argparse.ArgumentParser(description="Упаковать папку в один TXT.")
    ap.add_argument('folder', help="Исходная папка")
    ap.add_argument('-o', '--output', default='packed.txt', help="Итоговый файл")
    ap.add_argument('-e', '--ext', default=None,
                    help="Расширения через запятую (например: .py,.js,.html). "
                         "По умолчанию — все текстовые файлы.")
    ap.add_argument('-x', '--exclude', default=None,
                    help="Дополнительные исключаемые папки через запятую.")
    ap.add_argument('--keep-binary', action='store_true',
                    help="Не пропускать бинарные файлы (просто без содержимого).")
    args = ap.parse_args()

    extensions = None
    if args.ext:
        extensions = {e.strip().lower() for e in args.ext.split(',') if e.strip()}

    exclude = set(DEFAULT_EXCLUDE)
    if args.exclude:
        exclude |= {e.strip() for e in args.exclude.split(',') if e.strip()}

    pack(Path(args.folder), Path(args.output), extensions,
         exclude, skip_binary=not args.keep_binary)

    print(f"Готово: {Path(args.output).resolve()}")


if __name__ == '__main__':
    main()