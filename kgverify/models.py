"""Download pinned model files and validate them before local use."""
import hashlib
from pathlib import Path
from urllib.request import urlopen
from .io import tls_context

ROOT = Path(__file__).resolve().parents[1] / "data"
MODELS = {
    "nli": ("cross-encoder/nli-MiniLM2-L6-H768", "b95119ce93d3e065de6214e38cd4a97b0f2f2c6d",
            "449024a8711a3e655cad410cb2192158f9897fc2a32b65dbb817922351150db7",
            "82139106e603ee4e1d5bc99d056ccbed5a92bc24848b1b5a7137c26e00d0dbf6"),
    "encoder": ("sentence-transformers/all-MiniLM-L6-v2", "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
                "4278337fd0ff3c68bfb6291042cad8ab363e1d9fbc43dcb499fe91c871902474",
                "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"),
}


def ensure_models(download=False):
    for name, (repo, version, weights, tokenizer) in MODELS.items():
        for remote, digest in (("onnx/model_qint8_arm64.onnx", weights), ("tokenizer.json", tokenizer)):
            path = ROOT / name / Path(remote).name
            if path.exists():
                content = path.read_bytes()
            elif download:
                url = f"https://huggingface.co/{repo}/resolve/{version}/{remote}"
                with urlopen(url, timeout=120, context=tls_context()) as response:
                    content = response.read()
            else:
                raise ValueError("请先运行 python3 -m kgverify.models 下载模型")
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError(f"模型文件校验失败 {path}")
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as f:
                    f.write(content)


if __name__ == "__main__":
    ensure_models(download=True)
    print("模型和分词器均通过 SHA-256 校验")
