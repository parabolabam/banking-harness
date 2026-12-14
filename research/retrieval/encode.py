"""Encode the public retrieval fixtures locally with multilingual MiniLM."""

import hashlib
import json
import sys
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parent
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
CACHE = Path.home() / ".cache" / "banking-harness" / REVISION


def artifact(name, sha256):
    path = CACHE / Path(name).name
    if not path.exists():
        url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
        with urlopen(url, timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise ValueError(f"Unexpected download for {name}")
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != sha256:
            raise ValueError(f"Corrupt cache file. Delete {path} and retry.")
    return str(path)


def encode(text, tokenizer, model):
    # Single inputs keep dynamic quantization independent of other fixtures.
    tokens = tokenizer.encode(text)
    if tokens.overflowing:
        raise ValueError(f"Split passage exceeding 128 tokens: {text[:60]}")
    inputs = {
        "input_ids": np.array([tokens.ids], dtype=np.int64),
        "attention_mask": np.array([tokens.attention_mask], dtype=np.int64),
        "token_type_ids": np.array([tokens.type_ids], dtype=np.int64),
    }
    hidden = model.run(["last_hidden_state"], inputs)[0][0]
    pooled = hidden[np.array(tokens.attention_mask, dtype=bool)].mean(axis=0)
    return (pooled / np.linalg.norm(pooled)).tolist()


def main(output):
    documents = json.loads((ROOT / "plata.json").read_text(encoding="utf-8"))
    queries = json.loads((ROOT / "queries.json").read_text(encoding="utf-8"))
    texts = [doc["title"] + "\n" + doc["text"] for doc in documents]
    texts.extend(q["query"] for q in queries)

    tokenizer = Tokenizer.from_file(artifact(
        "tokenizer.json",
        "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8",
    ))
    tokenizer.enable_truncation(max_length=128)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    model = ort.InferenceSession(artifact(
        "onnx/model_quint8_avx2.onnx",
        "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f",
    ), sess_options=options, providers=["CPUExecutionProvider"])
    vectors = {text: encode(text, tokenizer, model) for text in dict.fromkeys(texts)}
    output.write_text(json.dumps(vectors, allow_nan=False), encoding="utf-8")
    print(f"Wrote {len(vectors)} vectors to {output}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/phase3-vectors.json"))
