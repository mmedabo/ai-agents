"""Small local language model (all-MiniLM-L6-v2, 90 MB, runs on a normal processor).

It only suggests lines that may mean the same as a requirement. It never decides.
The app works without it. To install it: python -m app.model
"""
import hashlib
import io
import os
import tarfile
import urllib.request
from functools import lru_cache
from pathlib import Path

import numpy as np

URL = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"
SHA256 = "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3"
FOLDER = Path(os.environ.get("HR_MODEL", Path(__file__).parent.parent / "models" / "minilm"))


def ready() -> bool:
    return (FOLDER / "model.onnx").exists()


@lru_cache
def _load():
    import onnxruntime
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(FOLDER / "tokenizer.json"))
    tokenizer.enable_truncation(128)
    tokenizer.enable_padding()
    return tokenizer, onnxruntime.InferenceSession(str(FOLDER / "model.onnx"), providers=["CPUExecutionProvider"])


def embed(texts: list[str]) -> np.ndarray:
    tokenizer, session = _load()
    batch = tokenizer.encode_batch(texts)
    ids = np.array([b.ids for b in batch], dtype=np.int64)
    mask = np.array([b.attention_mask for b in batch], dtype=np.int64)
    hidden = session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
    vectors = (hidden * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
    return (vectors / np.linalg.norm(vectors, axis=1, keepdims=True)).astype(np.float32)


def install() -> None:
    data = urllib.request.urlopen(URL).read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("The downloaded model does not match the expected file. Nothing was installed.")
    FOLDER.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for name in ("model.onnx", "tokenizer.json"):
            (FOLDER / name).write_bytes(tar.extractfile(f"onnx/{name}").read())
    print("Model installed in", FOLDER)


if __name__ == "__main__":
    install()
