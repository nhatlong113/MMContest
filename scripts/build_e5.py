"""Build the runtime E5 embedding model (SYSTEM_DESIGN.md §16.1: ≤ 512 MB RAM, ONNX int8, no PyTorch).

Downloads ``intfloat/multilingual-e5-small`` (``onnx/model.onnx`` + ``tokenizer.json``) from Hugging Face and
writes:

    models/e5-small-int8.onnx      weights uint8 (dynamic quantization), Vietnamese/ASCII vocabulary
    models/e5-tokenizer.json       the matching pruned tokenizer
    models/e5-manifest.json        source revision, sha256, sizes, settings, sanity numbers

Steps:

1. **Quantize** with ``onnxruntime.quantization.quantize_dynamic`` (weights *unsigned* int8, per tensor).
   The graph only uses generic operators (DynamicQuantizeLinear, MatMulInteger, DequantizeLinear), so it
   runs on any x86-64/ARM CPU — no AVX512-VNNI-only kernels; U8U8 avoids the U8S8 saturation issue on
   AVX2 CPUs without VNNI.
2. **Prune the vocabulary** to pieces made only of ASCII + Vietnamese letters (+ ``▁`` and a few
   punctuation marks), and slice the uint8 word-embedding rows to match. The full 250k-piece Unigram
   tokenizer alone costs ~280 MB of RSS. For text written with those characters the segmentation is
   *identical* (removed pieces can never match it; the lowest-score piece is kept so the ``<unk>`` score is
   unchanged) — the script verifies ids and embeddings against the unpruned model. Other scripts (emoji,
   CJK, …) degrade to ``<unk>``.

Run from the backend project (needs the dev dependency group):

    cd backend && uv run --with ml-dtypes python ../scripts/build_e5.py [--cache-dir DIR] [--revision SHA]

(``onnxruntime.quantization`` imports ``ml_dtypes``, which is not a declared dev dependency yet.)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
REPO_ID = "intfloat/multilingual-e5-small"
# Pinned for reproducible builds (main as of 2026-12-02).
DEFAULT_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
MODEL_FILE = "e5-small-int8.onnx"
TOKENIZER_FILE = "e5-tokenizer.json"
MANIFEST_FILE = "e5-manifest.json"

_VI = "aàáảãạăằắẳẵặâầấẩẫậeèéẻẽẹêềếểễệiìíỉĩịoòóỏõọôồốổỗộơờớởỡợuùúủũụưừứửữựyỳýỷỹỵđ"
ALLOWED_CHARS = frozenset(
    {chr(c) for c in range(0x20, 0x7F)} | set(_VI) | set(_VI.upper()) | set("▁–—‘’“”…₫°×·")
)

SANITY_PAIRS: tuple[tuple[str, str], ...] = (
    ("query: cơm sườn nướng", "passage: Cơm tấm sườn nướng. Sườn heo nướng than, ăn kèm bì chả."),
    ("query: cơm sườn nướng", "passage: Trà sữa trân châu đường đen."),
    ("query: sườn", "query: sườn heo"),
    ("query: sườn", "query: gạo tẻ"),
)
VERIFY_TEXTS: tuple[str, ...] = (
    "query: Tuần này ăn trưa khoảng 35k một bữa, không cay, đừng lặp món, gần cổng B",
    "query: tuan nay an trua khoang 35k mot bua, khong cay, dung lap mon",
    "query: tối nay 2 người, 80k, không cay — dị ứng đậu phộng!",
    "passage: Bún bò Huế. Bún bò cay nồng, chả cua, giò heo. bún, bò, cay",
    "passage: Bánh mì ốp la; trứng gà, pa-tê, dưa leo (đặc biệt) 25.000₫",
    "query: còn 2 ký sườn, 5 ký gạo, trứng còn 30 quả; sữa 1,5 lít",
    "query: Cà phê sữa đá, trà đào cam sả, sinh tố bơ",
    "query: I want cheap food near the campus, no seafood please",
    "passage: Xôi gà xé, xôi xéo, xôi mặn — ĐẶC SẢN Hà Nội",
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _mb(path: Path) -> str:
    return f"{path.stat().st_size / 1e6:.1f} MB"


def _tokenizer(path: Path) -> Any:
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(path))
    tok.enable_truncation(max_length=256)
    pad_id = tok.token_to_id("<pad>")
    tok.enable_padding(pad_id=pad_id if pad_id is not None else 1, pad_token="<pad>")
    return tok


def _encode(model_path: Path, tokenizer_path: Path, texts: list[str]) -> np.ndarray:
    import onnxruntime as ort

    enc = _tokenizer(tokenizer_path).encode_batch(texts)
    ids = np.array([e.ids for e in enc], dtype=np.int64)
    mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
    sess = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
    feeds = {"input_ids": ids, "attention_mask": mask}
    if any(i.name == "token_type_ids" for i in sess.get_inputs()):
        feeds["token_type_ids"] = np.zeros_like(ids)
    hidden = np.asarray(sess.run(None, feeds)[0], dtype=np.float32)
    m = mask[:, :, None].astype(np.float32)
    pooled = (hidden * m).sum(axis=1) / np.clip(m.sum(axis=1), 1e-9, None)
    out: np.ndarray = pooled / np.linalg.norm(pooled, axis=1, keepdims=True)
    return out


def prune_vocabulary(tok_json: dict[str, Any], model: Any) -> list[int]:
    """Keep Vietnamese/ASCII pieces; remap tokenizer ids and slice the word-embedding initializer in place.

    Returns the kept original ids (``new id → old id``).
    """
    from onnx import numpy_helper

    vocab: list[list[Any]] = tok_json["model"]["vocab"]
    special = {t["id"] for t in tok_json["added_tokens"]}
    min_score = min(range(len(vocab)), key=lambda i: vocab[i][1])
    keep = [
        i
        for i, (piece, _score) in enumerate(vocab)
        if i in special or i == min_score or all(c in ALLOWED_CHARS for c in piece)
    ]
    new_id = {old: new for new, old in enumerate(keep)}

    tok_json["model"]["vocab"] = [vocab[i] for i in keep]
    tok_json["model"]["unk_id"] = new_id[tok_json["model"]["unk_id"]]
    for t in tok_json["added_tokens"]:
        t["id"] = new_id[t["id"]]
    for spec in (tok_json.get("post_processor") or {}).get("special_tokens", {}).values():
        spec["ids"] = [new_id[i] for i in spec["ids"]]

    gathers = [n for n in model.graph.node if n.op_type == "Gather" and "input_ids" in n.input]
    if len(gathers) != 1:
        raise RuntimeError(f"expected one word-embedding Gather on input_ids, found {len(gathers)}")
    table_name = gathers[0].input[0]
    init = next(i for i in model.graph.initializer if i.name == table_name)
    table = numpy_helper.to_array(init)
    if table.shape[0] < len(vocab):
        raise RuntimeError(f"embedding table {table.shape} smaller than vocabulary {len(vocab)}")
    init.CopyFrom(numpy_helper.from_array(np.ascontiguousarray(table[keep]), name=table_name))
    return keep


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--revision", default=DEFAULT_REVISION, help="Hugging Face commit (default: pinned)")
    parser.add_argument("--cache-dir", type=Path, default=None, help="Hugging Face download cache directory")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "models")
    args = parser.parse_args(argv)

    import onnx
    from huggingface_hub import hf_hub_download
    from onnxruntime.quantization import QuantType, quantize_dynamic

    cache = str(args.cache_dir) if args.cache_dir else None
    print(f"Downloading {REPO_ID}@{args.revision[:10]} …", flush=True)
    fp32 = Path(hf_hub_download(REPO_ID, "onnx/model.onnx", revision=args.revision, cache_dir=cache))
    tokenizer = Path(hf_hub_download(REPO_ID, "tokenizer.json", revision=args.revision, cache_dir=cache))
    print(f"  fp32 model  {_mb(fp32)}\n  tokenizer   {_mb(tokenizer)}", flush=True)

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    model_out = out_dir / MODEL_FILE
    tok_out = out_dir / TOKENIZER_FILE

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp = Path(tmp_dir)
        q_full = tmp / "int8-full.onnx"
        print("Quantizing (dynamic, weights uint8, per tensor) …", flush=True)
        quantize_dynamic(
            model_input=fp32,
            model_output=q_full,
            weight_type=QuantType.QUInt8,
            per_channel=False,
            reduce_range=False,
        )

        print("Pruning the vocabulary to Vietnamese/ASCII pieces …", flush=True)
        tok_json = json.loads(tokenizer.read_text(encoding="utf-8"))
        n_full = len(tok_json["model"]["vocab"])
        model = onnx.load(str(q_full))
        keep = prune_vocabulary(tok_json, model)
        onnx.save(model, str(model_out))
        tok_out.write_text(json.dumps(tok_json, ensure_ascii=False), encoding="utf-8")
        print(f"  kept {len(keep)} / {n_full} pieces", flush=True)

        # Verify: identical ids (after remapping) and identical embeddings vs the unpruned int8 model.
        full_tok, pruned_tok = _tokenizer(tokenizer), _tokenizer(tok_out)
        for text in VERIFY_TEXTS:
            old_ids = full_tok.encode(text).ids
            new_ids = [keep[i] for i in pruned_tok.encode(text).ids]
            if old_ids != new_ids:
                print(f"TOKENIZATION CHANGED for {text!r}", file=sys.stderr)
                return 1
        e_full = _encode(q_full, tokenizer, list(VERIFY_TEXTS))
        e_pruned = _encode(model_out, tok_out, list(VERIFY_TEXTS))
        prune_agreement = float(np.min(np.sum(e_full * e_pruned, axis=1)))
        print(f"  min cos(int8 full, int8 pruned) = {prune_agreement:.6f}")

    # Sanity: int8 must agree with fp32 and rank related pairs above unrelated ones.
    texts = [t for pair in SANITY_PAIRS for t in pair] + list(VERIFY_TEXTS)
    e_fp = _encode(fp32, tokenizer, texts)
    e_q = _encode(model_out, tok_out, texts)
    agreement = float(np.min(np.sum(e_fp * e_q, axis=1)))
    sims = [float(e_q[2 * i] @ e_q[2 * i + 1]) for i in range(len(SANITY_PAIRS))]
    print("Sanity check (int8 cosine):")
    for (a, b), s in zip(SANITY_PAIRS, sims, strict=True):
        print(f"  {s:.4f}  {a!r} ~ {b!r}")
    print(f"  min cos(fp32, int8 pruned) over {len(texts)} texts = {agreement:.4f}")
    ok = sims[0] > sims[1] and sims[2] > sims[3] and agreement > 0.95 and prune_agreement > 0.9999

    manifest = {
        "repo_id": REPO_ID,
        "revision": args.revision,
        "source_files": {"onnx/model.onnx": _sha256(fp32), "tokenizer.json": _sha256(tokenizer)},
        "quantization": {
            "method": "onnxruntime.quantization.quantize_dynamic",
            "weight_type": "QUInt8",
            "per_channel": False,
            "reduce_range": False,
        },
        "vocabulary": {"pieces_kept": len(keep), "pieces_original": n_full, "charset": "ascii+vietnamese"},
        "files": {
            MODEL_FILE: {"sha256": _sha256(model_out), "bytes": model_out.stat().st_size},
            TOKENIZER_FILE: {"sha256": _sha256(tok_out), "bytes": tok_out.stat().st_size},
        },
        "pooling": "mean (attention mask), L2-normalized; prefixes 'query: ' / 'passage: '",
        "sanity": {
            "min_cos_fp32_int8": round(agreement, 4),
            "min_cos_int8_full_vs_pruned": round(prune_agreement, 6),
            "pair_cosines": [round(s, 4) for s in sims],
        },
    }
    (out_dir / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")

    print(f"Wrote {model_out} ({_mb(model_out)})")
    print(f"Wrote {tok_out} ({_mb(tok_out)})")
    print(f"Wrote {out_dir / MANIFEST_FILE}")
    if not ok:
        print("SANITY CHECK FAILED", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
