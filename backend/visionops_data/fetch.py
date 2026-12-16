"""Downloads a dataset from its publisher, checks its fingerprint and unpacks it."""
import hashlib
import shutil
import subprocess
from pathlib import Path

import httpx

from .catalog import DATASETS


def download(url: str, target, sha256: str) -> None:
    digest = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as response, open(target, "wb") as file:
        response.raise_for_status()
        for chunk in response.iter_bytes(1 << 20):
            digest.update(chunk)
            file.write(chunk)
    if digest.hexdigest() != sha256:
        raise ValueError(f"{url} is not the expected file. Its fingerprint is {digest.hexdigest()}")


def unpack(dataset: str, work: Path) -> Path:
    """Returns the folder that holds the categories (and split.csv, if the dataset has one)."""
    facts, archive, root = DATASETS[dataset], work / "archive.tar", work / dataset
    root.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {facts['name']}", flush=True)
    try:
        download(facts["archive_url"], archive, facts["archive_sha256"])
    except httpx.HTTPStatusError as error:
        if "mirror_url" not in facts:
            raise
        print(f"The publisher answered {error.response.status_code}. Using the copy", flush=True)
        download(facts["mirror_url"], archive, facts["archive_sha256"])
    print("Fingerprint matches. Unpacking", flush=True)
    subprocess.run(["tar", "xf", str(archive), "-C", str(root), "--no-same-owner"], check=True,
                   env={"XZ_OPT": "-T0", "PATH": "/usr/bin:/bin"})
    archive.unlink()
    if "split_url" in facts:
        download(facts["split_url"], root / "split.csv", facts["split_sha256"])
    # Some archives wrap everything in one folder
    first = facts["categories"][0]
    if not (root / first).is_dir():
        inner = next(p.parent for p in root.glob(f"*/{first}") if p.is_dir())
        if (root / "split.csv").exists():
            shutil.move(root / "split.csv", inner / "split.csv")
        root = inner
    return root
