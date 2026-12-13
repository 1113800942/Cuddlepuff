"""把 MOSS-TTS-Nano 官方 ONNX 运行代码（Apache-2.0）复制进 vendor/moss_tts_nano_onnx/（第三方代码放 vendor，和 Anime2.5DRig 一样），
只做下面几处改动，并写进 NOTICE。用法：python _tools/vendor_moss.py <官方仓库 src 文件夹>"""
import shutil, sys
from pathlib import Path

src = Path(sys.argv[1])
dst = Path(__file__).resolve().parents[1] / "vendor" / "moss_tts_nano_onnx"
dst.mkdir(parents=True, exist_ok=True)
FILES = ["ort_cpu_runtime.py", "onnx_tts_runtime.py", "text_normalization_pipeline.py",
         "tts_robust_normalizer_single_script.py"]
TORCH_LOADER_BODY = '''        waveform, sample_rate = torchaudio.load(str(Path(reference_audio_path).expanduser().resolve()))
        waveform = waveform.to(torch.float32)
        target_sample_rate = int(self.codec_meta["codec_config"]["sample_rate"])
        target_channels = int(self.codec_meta["codec_config"]["channels"])
        if sample_rate != target_sample_rate:
            waveform = torchaudio.functional.resample(waveform, sample_rate, target_sample_rate)
        current_channels = int(waveform.shape[0])
        if current_channels == target_channels:
            pass
        elif current_channels == 1 and target_channels > 1:
            waveform = waveform.repeat(target_channels, 1)
        elif current_channels > 1 and target_channels == 1:
            waveform = waveform.mean(dim=0, keepdim=True)
        else:
            raise ValueError(f"Unsupported reference audio channel conversion: {current_channels} -> {target_channels}")
        return waveform.unsqueeze(0).detach().cpu().numpy().astype(np.float32, copy=False)
'''
EDITS = {
    "onnx_tts_runtime.py": [
        ("import torch\nimport torchaudio\n", ""),
        ("from moss_tts_nano.defaults import DEFAULT_OUTPUT_DIR\n", "DEFAULT_OUTPUT_DIR = Path(\".\")\n"),
        ("from text_normalization_pipeline import", "from .text_normalization_pipeline import"),
        ("from ort_cpu_runtime import", "from .ort_cpu_runtime import"),
        # 不自动下载：模型随安装包带着，缺了直接报错
        ("    _download_default_browser_onnx_assets(resolved_model_dir)\n",
         "    raise FileNotFoundError(resolved_model_dir)  # Cuddlepuff: no auto-download\n"),
        # 不建输出文件夹（桌宠不写文件）
        ("        self.output_dir.mkdir(parents=True, exist_ok=True)\n", ""),
        # 读参考录音：不用 torch，由调用方给 reference_loader(path, rate, channels) -> (1, channels, n) float32
        (TORCH_LOADER_BODY,
         "        target_sample_rate = int(self.codec_meta[\"codec_config\"][\"sample_rate\"])\n"
         "        target_channels = int(self.codec_meta[\"codec_config\"][\"channels\"])\n"
         "        return self.reference_loader(reference_audio_path, target_sample_rate, target_channels)\n"),
    ],
    "text_normalization_pipeline.py": [
        ("from tts_robust_normalizer_single_script import", "from .tts_robust_normalizer_single_script import"),
    ],
}
for name in FILES:
    text = (src / name).read_text(encoding="utf-8")
    for old, new in EDITS.get(name, []):
        if text.count(old) != 1:
            raise SystemExit(f"{name}: expected exactly one match for {old[:60]!r}, found {text.count(old)}")
        text = text.replace(old, new)
    if name == "onnx_tts_runtime.py":
        assert "torch" not in text.split("def _load_reference_audio")[0], "torch left before loader"
    (dst / name).write_text(text, encoding="utf-8")
shutil.copy(src / "LICENSE", dst / "LICENSE")
(dst / "__init__.py").write_text('"""MOSS-TTS-Nano ONNX runtime (OpenMOSS, Apache-2.0). See NOTICE."""\n', encoding="utf-8")
(dst / "NOTICE").write_text(
    "Files in this folder are from https://github.com/OpenMOSS/MOSS-TTS-Nano (Apache License 2.0, see LICENSE).\n"
    "Modified by Cuddlepuff (2026-12-12): removed torch/torchaudio (reference audio is loaded by the caller via\n"
    "reference_loader), removed automatic model download and output-folder creation, made imports package-relative.\n",
    encoding="utf-8")
print("vendored into", dst)
