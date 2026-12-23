"""Offline sentence embeddings with corpus-specific atomic disk cache."""
import os
from pathlib import Path
import tempfile

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

DATA = Path(__file__).resolve().parents[1] / "data"


class Transformer:
    def __init__(self, name):
        folder = DATA / name
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        self.session = ort.InferenceSession(str(folder / "model_qint8_arm64.onnx"),
                                            opts, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.no_truncation()
        self.tokenizer.enable_padding(pad_id=1 if name == "nli" else 0,
                                      pad_token="<pad>" if name == "nli" else "[PAD]")
        if name == "encoder":
            self.tokenizer.enable_truncation(max_length=192)

    def run(self, items):
        rows = self.tokenizer.encode_batch(items)
        mask = np.array([x.attention_mask for x in rows], dtype=np.int64)
        if mask.shape[1] > 512:
            raise ValueError("输入超过模型上下文")
        arrays = {"input_ids": np.array([x.ids for x in rows], dtype=np.int64),
                  "attention_mask": mask, "token_type_ids": np.zeros_like(mask)}
        inputs = {i.name: arrays[i.name] for i in self.session.get_inputs()}
        return self.session.run(None, inputs)[0], mask

    def embed(self, texts):
        states, mask = self.run(texts)
        pooled = (states * mask[:, :, None].astype("float32")).sum(1)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-8)


class DenseIndex:
    def __init__(self, docs, digest):
        self.encoder = Transformer("encoder")
        self.keys = [(d, i) for d in sorted(docs) for i in range(len(docs[d]["abstract"]))]
        path = DATA / ("vectors-v2-" + digest + ".npy")
        if not path.exists():
            order = sorted(range(len(self.keys)), key=lambda i: len(self._sentence(docs, i)))
            matrix = np.empty((len(order), 384), dtype=np.float32)
            for start in range(0, len(order), 48):
                indices = order[start:start + 48]
                matrix[indices] = self.encoder.embed([self._sentence(docs, i) for i in indices])
            with tempfile.NamedTemporaryFile(dir=DATA, delete=False) as tmp:
                np.save(tmp, matrix, allow_pickle=False)
            os.replace(tmp.name, path)
        self.matrix = np.load(path, mmap_mode="r", allow_pickle=False)
        if self.matrix.shape != (len(self.keys), 384):
            raise ValueError(f"向量缓存异常，请移走 {path} 后重建")

    def _sentence(self, docs, i):
        doc, sid = self.keys[i]
        return docs[doc]["abstract"][sid]

    def search(self, claim, limit):
        scores = self.matrix @ self.encoder.embed([claim])[0]
        return [(self.keys[i], float(scores[i])) for i in np.argsort(-scores, kind="stable")[:limit]]
