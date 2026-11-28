from hashlib import sha256
from pathlib import Path


def generate_fingerprint(path: str) -> str:
    file_path = Path(path)
    digest = sha256()
    digest.update(file_path.name.encode("utf-8"))
    digest.update(str(file_path.stat().st_size if file_path.exists() else 0).encode("utf-8"))
    return digest.hexdigest()


def wipe_storage(path: str) -> dict[str, str]:
    target = Path(path)
    if target.exists() and target.is_file():
        target.write_bytes(b"")
        return {"status": "wiped", "path": str(target)}
    return {"status": "skipped", "path": str(target)}
