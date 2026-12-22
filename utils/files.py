from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile


@contextmanager
def writing(target: Path):
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=target.suffix, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        yield temporary
        if not temporary.stat().st_size:
            raise ValueError(f"生成了空文件：{target}")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def save(target: Path, data: bytes):
    with writing(target) as temporary:
        temporary.write_bytes(data)
