"""Scarica i modelli durante la costruzione dell'immagine e ne controlla l'impronta."""

import hashlib
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models"
PARAKEET = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2"
SHA256 = {
    PARAKEET: "a2bc508667e1016024d4a335627c1f3d866a0b9e70a2279fed299b18e756e3d1",
    "silero_vad.onnx": "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
}


def download(name: str, target: Path) -> None:
    urllib.request.urlretrieve(f"{RELEASES}/{name}", target)
    with target.open("rb") as file:
        found = hashlib.file_digest(file, "sha256").hexdigest()
    if found != SHA256[name]:
        sys.exit(f"{name}: impronta diversa da quella attesa ({found})")


models = Path(sys.argv[1])
models.mkdir(parents=True)
download("silero_vad.onnx", models / "silero_vad.onnx")
with tempfile.TemporaryDirectory() as tmp:
    archive = Path(tmp) / PARAKEET
    download(PARAKEET, archive)
    with tarfile.open(archive) as tar:
        for member in tar:
            name = Path(member.name).name
            if name.endswith((".onnx", "tokens.txt", "bpe.vocab")):
                member.name = name
                tar.extract(member, models, filter="data")
