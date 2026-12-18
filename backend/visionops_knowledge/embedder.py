"""Turns text into 384 numbers that describe its meaning, using bge-small-en-v1.5 on the processor.

Texts with a similar meaning get similar numbers, even when the words differ.
"""
from threading import Lock

import numpy as np

BATCH = 16
MAX_TOKENS = 512
# The model's authors say to put this in front of a question, but not in front of a passage
QUERY = "Represent this sentence for searching relevant passages: "


class Embedder:
    """Downloads and loads the model when it is first needed."""

    def __init__(self, release):
        self._release, self._lock = release, Lock()
        self._session = self._tokenizer = None

    def _load(self) -> None:
        import onnxruntime
        from tokenizers import Tokenizer

        tokenizer = Tokenizer.from_file(str(self._release.path("tokenizer.json")))
        tokenizer.enable_truncation(MAX_TOKENS)
        tokenizer.enable_padding()
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2  # the free server offers at most 2 cores
        options.enable_cpu_mem_arena = False  # gives memory back after each batch
        self._session = onnxruntime.InferenceSession(
            str(self._release.path("onnx/model.onnx")), options, providers=["CPUExecutionProvider"])
        self._tokenizer = tokenizer

    def _batch(self, texts: list[str]) -> np.ndarray:
        with self._lock:
            if self._session is None:
                self._load()
            read = self._tokenizer.encode_batch(texts)
            inputs = {"input_ids": [r.ids for r in read], "attention_mask": [r.attention_mask for r in read],
                      "token_type_ids": [r.type_ids for r in read]}
            states = self._session.run(None, {k: np.array(v, np.int64) for k, v in inputs.items()})[0]
        first = states[:, 0]  # this model keeps the meaning of the whole text in its first position
        return first / np.linalg.norm(first, axis=1, keepdims=True)

    def passages(self, texts: list[str]) -> np.ndarray:
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # similar lengths waste less time
        result = np.zeros((len(texts), 384), np.float32)
        for start in range(0, len(order), BATCH):
            chosen = order[start:start + BATCH]
            result[chosen] = self._batch([texts[i] for i in chosen])
        return result

    def question(self, text: str) -> np.ndarray:
        return self._batch([QUERY + text])[0]


def as_text(vector: np.ndarray) -> str:
    """The form the database reads."""
    return "[" + ",".join(f"{v:.6f}" for v in vector) + "]"
