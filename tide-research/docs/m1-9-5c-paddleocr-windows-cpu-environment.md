# M1.9.5C — Controlled PaddleOCR Windows CPU Environment Provisioning

**Status: Isolated Windows x64 / Python 3.11.9 CPU environment (`.venv-ocr`) provisioned from 72 hash-verified binary wheels and runtime-import verified; NO OCR model weights downloaded and NO real OCR inference run.**

No GPU/CUDA packages were installed, no OCR models were downloaded, no Windows Firewall or machine-wide security policies were changed, the main EKOS `.venv` and active `miniconda3` Python environments were verified unchanged, M1.9.1 contracts and `OCRAdapter` registration architecture were untouched, and no commits or pushes were performed.

**Scope: this milestone verifies environment provisioning only. It is not an OCR qualification: no model was loaded and no text was recognized.** Section 7 records corrections made in M1.9.5C.1; adapter compatibility work is in [m1-9-5c1-paddleocr-adapter-compatibility.md](m1-9-5c1-paddleocr-adapter-compatibility.md).

## 1. Pre-provisioning inspection

| Item | Observed value |
| --- | --- |
| Existing venv directories | `.venv` only (`.venv-ocr` did not exist) |
| Python 3.11 interpreter | `C:\Users\alena\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.11_qbz5n2kfra8p0\python.exe` (`py -3.11`) |
| Python 3.11 version / ABI | `3.11.9 (tags/v3.11.9:de54cf5, Apr  2 2024, 10:12:12) [MSC v.1938 64 bit (AMD64)]`, `('64bit', 'WindowsPE')`, `AMD64` |
| Python 3.11 `base_prefix` | `C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.11_3.11.2544.0_x64__qbz5n2kfra8p0` |
| Python 3.11 `pip` (resolver; differs from the venv's pip, see section 7) | `25.1.1` |
| Pre-existing Paddle packages (Py 3.11) | `paddleocr: None`, `paddlex: None`, `paddle: None` |
| Free disk space (`C:`) | `167.20 GB` free / `510.63 GB` total |
| Baseline active Python (`miniconda3`, Py 3.13.11) | `pip freeze` SHA-256 `44b8c2c7c3a0acdaea685f94d10b078abc44da0643bacdf2085169d2fa8a5f5c` (`203` lines) |
| Baseline EKOS `.venv` (Py 3.13.11) | `pip freeze` SHA-256 `8468fc85574316bc2757f9bb03b18d135b904a75a20014a11f6a9b3094509eca` (`91` lines) |

## 2. Dependency resolution and wheel verification

- **Package index:** `https://pypi.org/simple`
- **Resolution directory (outside repo & venv):** `C:\Users\alena\AppData\Local\Temp\m195c-ocr-resolve`
- **Wheel download directory (outside repo & venv):** `C:\Users\alena\AppData\Local\Temp\m195c-ocr-wheels`
- **Lock file:** `C:\Users\alena\AppData\Local\Temp\m195c-ocr-resolve\requirements-locked.txt` (SHA-256 `bf484daf164f8f69b8b0e7ff6e34635bb3425da443680fe18688eb91f3b89dc4`)
- **Resolution result:** **72 binary wheels (`--only-binary=:all:`), 0 GPU/CUDA packages, exactly 1 OpenCV package (`opencv-contrib-python==4.10.0.84`)**, total downloaded size `218.94 MB` (decimal: 218,941,307 bytes = `208.80 MiB`).
- **Key resolved constraints:**
  - `paddleocr==3.8.0` -> `paddlex[ocr-core]==3.8.0`
  - `paddlepaddle==3.2.2` (`cp311-cp311-win_amd64.whl`, CPU build)
  - `opencv-contrib-python==4.10.0.84` (`cp37-abi3-win_amd64.whl`) — no `opencv-python-headless` installed
  - `numpy==2.3.5` (`cp311-cp311-win_amd64.whl`) — satisfies `paddlex` (`>=1.24,<2.4`), `paddlepaddle` (`>=1.21`), `opencv-contrib-python==4.10.0.84` (`>=1.23.5`), and `shapely==2.2.0` (`>=1.26`)
  - `PyYAML==6.0.2` (`cp311-cp311-win_amd64.whl`) — backtracked cleanly from `6.0.5` to satisfy `paddlex==3.8.0`
- **Independent on-disk hash verification:** `Verified wheels: 72/72 | total_mb=218.94 | Missing: [] | Extra: [] | Mismatches: []`.

### Commands executed

1. Dry-run resolution & JSON report:

   ```powershell
   New-Item -ItemType Directory -Force -Path C:\Users\alena\AppData\Local\Temp\m195c-ocr-resolve | Out-Null
   py -3.11 -m pip install --dry-run --ignore-installed --only-binary=:all: --index-url https://pypi.org/simple --report C:\Users\alena\AppData\Local\Temp\m195c-ocr-resolve\pip-report.json "paddleocr==3.8.0" "paddlex[ocr-core]==3.8.0" "paddlepaddle==3.2.2" "opencv-contrib-python==4.10.0.84"
   ```

2. Hash-locked wheel download:

   ```powershell
   New-Item -ItemType Directory -Force -Path C:\Users\alena\AppData\Local\Temp\m195c-ocr-wheels | Out-Null
   py -3.11 -m pip download --require-hashes --no-deps --only-binary=:all: --index-url https://pypi.org/simple --dest C:\Users\alena\AppData\Local\Temp\m195c-ocr-wheels -r C:\Users\alena\AppData\Local\Temp\m195c-ocr-resolve\requirements-locked.txt
   ```

3. Isolated venv creation (only after 72/72 wheel hash verification succeeded and `.venv-ocr` confirmed absent):

   ```powershell
   py -3.11 -m venv .venv-ocr
   ```

4. Offline hash-locked installation (zero network access, zero unpinned upgrades):

   ```powershell
   .venv-ocr\Scripts\python.exe -m pip install --no-index --find-links C:\Users\alena\AppData\Local\Temp\m195c-ocr-wheels --no-deps --require-hashes --only-binary=:all: -r C:\Users\alena\AppData\Local\Temp\m195c-ocr-resolve\requirements-locked.txt
   ```

   Note: `venv` initially contained `setuptools 65.5.0`, which `pip` replaced with resolved `setuptools 84.2.1` from the verified wheel directory. Installed distribution count in `.venv-ocr`: `73` (the 72 locked wheels + `pip`). `.venv-ocr` `pip freeze` SHA-256: `4c0b2bd5801309e5ce2e0741798a6e473b97941f55fc64b729558294b7454a8e` (`71` lines; `pip freeze` omits `setuptools` by default).

### Complete resolved wheel and SHA-256 lock table (72 wheels)

| Package | Version | Wheel filename | SHA-256 |
| --- | --- | --- | --- |
| `aiohappyeyeballs` | `2.7.1` | `aiohappyeyeballs-2.7.1-py3-none-any.whl` | `9243213661e29250eb41368e5daa826fc017156c3b8a11440826b2e3ed376472` |
| `aiohttp` | `3.14.5` | `aiohttp-3.14.5-cp311-cp311-win_amd64.whl` | `6f275c11d1aa6d4c458e05a68be084efe3c55a113d99e3f46a318098e52948fc` |
| `aiosignal` | `1.4.0` | `aiosignal-1.4.0-py3-none-any.whl` | `053243f8b92b990551949e63930a839ff0cf0b0ebbe0597b0f3fb19e1a0fe82e` |
| `aistudio_sdk` | `0.3.9` | `aistudio_sdk-0.3.9-py3-none-any.whl` | `41621d052ddb7a58643438a7ca541f58ef0ab94a2acdfff0a71db81bf68dc027` |
| `annotated-types` | `0.8.0` | `annotated_types-0.8.0-py3-none-any.whl` | `f072f4d804ea359e4eaf198b1af7a8b0943881a87f31bb764f8bf219bb9419e0` |
| `anyio` | `4.16.0` | `anyio-4.16.0-py3-none-any.whl` | `c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026` |
| `attrs` | `26.1.0` | `attrs-26.1.0-py3-none-any.whl` | `c647aa4a12dfbad9333ca4e71fe62ddc36f4e63b2d260a37a8b83d2f043ac309` |
| `bce-python-sdk` | `0.9.87` | `bce_python_sdk-0.9.87-py3-none-any.whl` | `fa9103e49b6fe9e870b00fdfa8496c761acfd2552fb1dc8cc8def781abab01f9` |
| `certifi` | `2026.11.20` | `certifi-2026.11.20-py3-none-any.whl` | `7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f` |
| `cffi` | `2.1.1` | `cffi-2.1.1-cp311-cp311-win_amd64.whl` | `42f6930c31dc7f50732c9ae793c2786c7b6b044195967bbdde40bb9be81c4cc0` |
| `chardet` | `7.7.0` | `chardet-7.7.0-cp311-cp311-win_amd64.whl` | `6f70dbc2dd14145d9b4011bce5a207f7ecc26e6bea49b5e87f6cac3b84261089` |
| `charset-normalizer` | `3.5.3` | `charset_normalizer-3.5.3-cp311-cp311-win_amd64.whl` | `cd5422fd4f8a7859846c9289e310dd95c0d1890c31819667942753e510f88f69` |
| `click` | `8.5.1` | `click-8.5.1-py3-none-any.whl` | `8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37` |
| `colorama` | `0.4.6` | `colorama-0.4.6-py2.py3-none-any.whl` | `4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6` |
| `colorlog` | `6.12.0` | `colorlog-6.12.0-py3-none-any.whl` | `30d392604e9110045a2c2aeefc27d7a017abbab63f3a8aee594eac0801df784e` |
| `crc32c` | `2.9.post0` | `crc32c-2.9.post0-cp311-cp311-win_amd64.whl` | `7e18fe7151234cd06dc4c29a9ed82fc2cf5e3d5b5569a08e2706ef91e1329ce9` |
| `cryptography` | `51.0.1` | `cryptography-51.0.1-cp311-abi3-win_amd64.whl` | `4cff43c6fde29acf0466adca952a9be5832e08fc4486d2e2bc500578b15c4854` |
| `filelock` | `4.7.0` | `filelock-4.7.0-py3-none-any.whl` | `4683ff145006a0a568ae9ebcacedab5b7c36974ff1852beb8d24eb543b68769b` |
| `frozenlist` | `1.8.0` | `frozenlist-1.8.0-cp311-cp311-win_amd64.whl` | `ac913f8403b36a2c8610bbfd25b8013488533e71e62b4b4adce9c86c8cea905b` |
| `fsspec` | `2026.9.0` | `fsspec-2026.9.0-py3-none-any.whl` | `8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f` |
| `future` | `1.0.0` | `future-1.0.0-py3-none-any.whl` | `929292d34f5872e70396626ef385ec22355a1fae8ad29e1a734c3e43f9fbc216` |
| `h11` | `0.16.0` | `h11-0.16.0-py3-none-any.whl` | `63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86` |
| `hf-xet` | `1.8.2` | `hf_xet-1.8.2-cp38-abi3-win_amd64.whl` | `314b8ad7f03acfa754cbe42f4e3776da9b5f5e53ee833a5de529ed098cceaaa2` |
| `httpcore` | `1.0.9` | `httpcore-1.0.9-py3-none-any.whl` | `2d400746a40668fc9dec9810239072b40b4484b640a8c38fd654a024c7a1bf55` |
| `httpcore2` | `2.18.1` | `httpcore2-2.18.1-py3-none-any.whl` | `7efa2a2bb6ee1c499859276252e65083b7ac434f9781a96c9a6d7178b9eec252` |
| `httpx` | `0.29.0` | `httpx-0.29.0-py3-none-any.whl` | `6734dcf742ced6e8018e45d3f9f7728975b6b3e1085a24f3e2c056069d858bd1` |
| `httpx2` | `2.18.1` | `httpx2-2.18.1-py3-none-any.whl` | `72412b3d2491b60287ed0d261b197e3b1b884212a2054925cc486a8f3d878372` |
| `huggingface_hub` | `2.8.0` | `huggingface_hub-2.8.0-py3-none-any.whl` | `e70940e7dda7b2c49d5bfe521d380501322ba9b96c33745318ffd902793c5ad6` |
| `idna` | `3.22` | `idna-3.22-py3-none-any.whl` | `31a31af1332d71003834bba75d6ace36b5c68932a27e803d745d3fb0e78988e4` |
| `imagesize` | `2.0.1` | `imagesize-2.0.1-py3-none-any.whl` | `ea0c9a0384df69ed86a943a15cde37d0360b82491b3910dc2215e202e62b5b02` |
| `modelscope` | `1.40.3` | `modelscope-1.40.3-py3-none-any.whl` | `a2d9e239e58de7c1162da4a54472defb98f4c076900dd7ebfed3370c694e2cb8` |
| `modelscope-hub` | `0.7.3` | `modelscope_hub-0.7.3-py3-none-any.whl` | `00f806768829b6b95062d562d467fca811f6f322c48fac948999e52f6aaf33ea` |
| `multidict` | `7.3.0` | `multidict-7.3.0-cp311-cp311-win_amd64.whl` | `efa5364bb003e5dd4b3c7545e64406253124be01740d97e54cbb9a84bd3986d2` |
| `networkx` | `3.6.1` | `networkx-3.6.1-py3-none-any.whl` | `d47fbf302e7d9cbbb9e2555a0d267983d2aa476bac30e90dfbe5669bd57f3762` |
| `numpy` | `2.3.5` | `numpy-2.3.5-cp311-cp311-win_amd64.whl` | `a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c` |
| `opencv-contrib-python` | `4.10.0.84` | `opencv_contrib_python-4.10.0.84-cp37-abi3-win_amd64.whl` | `47ec3160dae75f70e099b286d1a2e086d20dac8b06e759f60eaf867e6bdecba7` |
| `opt-einsum` | `3.3.0` | `opt_einsum-3.3.0-py3-none-any.whl` | `2455e59e3947d3c275477df7f5205b30635e266fe6dc300e3d9f9646bfcea147` |
| `packaging` | `26.4` | `packaging-26.4-py3-none-any.whl` | `81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2` |
| `paddleocr` | `3.8.0` | `paddleocr-3.8.0-py3-none-any.whl` | `50d4411047876b10f082ab8e65c0401535fb9f85120b6b435587236421c58010` |
| `paddlepaddle` | `3.2.2` | `paddlepaddle-3.2.2-cp311-cp311-win_amd64.whl` | `7ee7a0783de00a50f89a959aabfa83dd969ccce57e2c53f92f4d592d1df1aceb` |
| `paddlex` | `3.8.0` | `paddlex-3.8.0-py3-none-any.whl` | `5320c0fa6a60eb70a2e50478ebc173162e9fa8158777858a6d6a2d79ed03e350` |
| `pandas` | `3.1.2` | `pandas-3.1.2-cp311-cp311-win_amd64.whl` | `8d05bf79cd3527d60b2d43f64f3463ed959697e5eada0e26dcfb742d49058441` |
| `pillow` | `13.0.0` | `pillow-13.0.0-cp311-cp311-win_amd64.whl` | `d7710eb676e9bb68965cb045be0d333b4c0d7f9dfbaa7fbf121385b1588683d3` |
| `prettytable` | `3.19.0` | `prettytable-3.19.0-py3-none-any.whl` | `66d0eaf75f21198e92ce09e59a12c140be76c78b8a89252e7e87ac8994f96383` |
| `propcache` | `0.5.4` | `propcache-0.5.4-cp311-cp311-win_amd64.whl` | `e904d4d01f36bd6e197590be1533c44e06058771e0746dd073a8ebb3ef880858` |
| `protobuf` | `7.37.1` | `protobuf-7.37.1-cp310-abi3-win_amd64.whl` | `95e9203bdda228df098d4edee78602d00d31939189cddebd488e2c3990834cc8` |
| `psutil` | `7.2.2` | `psutil-7.2.2-cp37-abi3-win_amd64.whl` | `eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988` |
| `py-cpuinfo` | `9.0.0` | `py_cpuinfo-9.0.0-py3-none-any.whl` | `859625bc251f64e21f077d099d4162689c762b5d6a4c3c97553d56241c9674d5` |
| `pyclipper` | `1.4.0` | `pyclipper-1.4.0-cp311-cp311-win_amd64.whl` | `e9b973467d9c5fa9bc30bb6ac95f9f4d7c3d9fc25f6cf2d1cc972088e5955c01` |
| `pycparser` | `3.12` | `pycparser-3.12-py3-none-any.whl` | `a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e` |
| `pycryptodome` | `4.8.0` | `pycryptodome-4.8.0-cp39-abi3-win_amd64.whl` | `c8898b32d09d64b8101f02092f398e4754436a979c3d2a7897cfa8af2bccf008` |
| `pydantic` | `2.14.4` | `pydantic-2.14.4-py3-none-any.whl` | `653a2ad9f6d8858529c77c72717d0ea991d6c6837fe683246b2f4b2bbfc3fadc` |
| `pydantic_core` | `2.50.5` | `pydantic_core-2.50.5-cp311-cp311-win_amd64.whl` | `d4ebf349b1b60049e80df5d9ea6725b1b7e434a7d006474b0f664fa72a6b3c75` |
| `pypdfium2` | `5.15.2` | `pypdfium2-5.15.2-py3-none-win_amd64.whl` | `74d1bace34fb01c660d0b64344d5a4b7d276942b7c6623c88ab59ea21c5acfbd` |
| `python-bidi` | `0.6.12` | `python_bidi-0.6.12-cp311-cp311-win_amd64.whl` | `f466c4246e6473ccd60c5faae7d597616a18a058b965fd559ab7f070493ebabf` |
| `python-dateutil` | `4.0.0` | `python_dateutil-4.0.0-py3-none-any.whl` | `a5e246f79eb80475e691bf93862cead98decd8a498cf53ba0516fcdc0f50dc1c` |
| `PyYAML` | `6.0.2` | `PyYAML-6.0.2-cp311-cp311-win_amd64.whl` | `e10ce637b18caea04431ce14fabcf5c64a1c61ec9c56b071a4b7ca131ca52d44` |
| `requests` | `2.34.2` | `requests-2.34.2-py3-none-any.whl` | `2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0` |
| `ruamel.yaml` | `0.19.1` | `ruamel_yaml-0.19.1-py3-none-any.whl` | `27592957fedf6e0b62f281e96effd28043345e0e66001f97683aa9a40c667c93` |
| `safetensors` | `0.8.0` | `safetensors-0.8.0-cp310-abi3-win_amd64.whl` | `096ec1a98435df7beb08853bb5aa9081a84f23d0adc67ed1a0a10550f608373f` |
| `setuptools` | `84.2.1` | `setuptools-84.2.1-py3-none-any.whl` | `ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2` |
| `shapely` | `2.2.0` | `shapely-2.2.0-cp311-cp311-win_amd64.whl` | `806d399418b23eee7241736d572ad1e0b784782f9241d7c8e2cfceb00787831d` |
| `six` | `1.17.0` | `six-1.17.0-py2.py3-none-any.whl` | `4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274` |
| `tqdm` | `4.70.2` | `tqdm-4.70.2-py3-none-any.whl` | `5420da0446299e28e4ffacbf567e78f76c304202c830ce2d8333284137ec592e` |
| `truststore` | `0.10.5` | `truststore-0.10.5-py3-none-any.whl` | `9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c` |
| `typing-inspection` | `0.4.5` | `typing_inspection-0.4.5-py3-none-any.whl` | `bc210535442b39e1bf2805e0c7a17dfd6a4ace760c84c7f7d16245d23a6b1c39` |
| `typing_extensions` | `4.16.0` | `typing_extensions-4.16.0-py3-none-any.whl` | `481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8` |
| `tzdata` | `2026.6` | `tzdata-2026.6-py2.py3-none-any.whl` | `0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec` |
| `ujson` | `6.1.0` | `ujson-6.1.0-cp311-cp311-win_amd64.whl` | `637a4f7e720275f3aacd783ccca5c68b6e9abeeb91a4c6d723d0310838fff40a` |
| `urllib3` | `2.8.1` | `urllib3-2.8.1-py3-none-any.whl` | `12e17a1ecf5a4b92c85b50e43c624b039033bf0ffadb98f77cd8e53fa57b0435` |
| `wcwidth` | `0.9.6` | `wcwidth-0.9.6-cp310-abi3-win_amd64.whl` | `b5ed974aa361ba250d70d00aa03d6d5ba3badfb3c966c9243cc10c3ef7e0621d` |
| `yarl` | `1.25.1` | `yarl-1.25.1-cp311-cp311-win_amd64.whl` | `d7306dee25b8a0e737363f347362b875094b4dc4e367311470656ae420fdbf8e` |

## 3. Real CPU runtime verification (`.venv-ocr`)

Executed with `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True` and `PADDLE_PDX_CACHE_HOME=C:\Users\alena\AppData\Local\Temp\m195c-empty-paddlex-cache` set prior to Python imports (no OCR models downloaded):

| Check | Result |
| --- | --- |
| `sys.executable` | `C:\Users\alena\OneDrive\Desktop\EKOS\.venv-ocr\Scripts\python.exe` |
| `sys.version` | `3.11.9 (tags/v3.11.9:de54cf5, Apr  2 2024, 10:12:12) [MSC v.1938 64 bit (AMD64)]` |
| `numpy` import | `2.3.5` (OK) |
| `cv2` import | `4.10.0` from `.venv-ocr\Lib\site-packages\cv2\__init__.py` (OK) |
| `yaml` import | `6.0.2` (OK) |
| `paddle` import | `3.2.2` (OK; non-fatal `UserWarning: No ccache found` logged) |
| `paddle.is_compiled_with_cuda()` | `False` |
| `paddle.get_device()` | `cpu` |
| Minimal CPU tensor matmul (`float32` 2x2) | `OK [[19.0, 22.0], [43.0, 50.0]]` |
| OpenCV + NumPy PNG encode/decode round-trip | `OK (32, 64, 3)` |
| `paddlex` import | `3.8.0` (OK) |
| `paddleocr` import | `3.8.0` (OK) |
| `pip check` | `No broken requirements found.` |
| Isolated cache contents after imports | Only empty dirs `func_ret`, `locks`, `temp` (0 downloaded models) |

### Inspected real `PaddleOCR.__init__` signature (`paddleocr==3.8.0`)

Named parameters observed directly via `inspect.signature(PaddleOCR.__init__)`:

```text
self, doc_orientation_classify_model_name, doc_orientation_classify_model_dir,
doc_unwarping_model_name, doc_unwarping_model_dir,
text_detection_model_name, text_detection_model_dir,
textline_orientation_model_name, textline_orientation_model_dir,
textline_orientation_batch_size,
text_recognition_model_name, text_recognition_model_dir,
text_recognition_batch_size,
use_doc_orientation_classify, use_doc_unwarping, use_textline_orientation,
text_det_limit_side_len, text_det_limit_type, text_det_thresh,
text_det_box_thresh, text_det_unclip_ratio, text_det_input_shape,
text_rec_score_thresh, return_word_box, text_rec_input_shape,
lang, ocr_version, kwargs
```

- Confirmed **present** (all defaulting to `None`): `lang`, `text_detection_model_dir`, `text_recognition_model_dir`, `textline_orientation_model_dir`, `doc_orientation_classify_model_dir`, `doc_unwarping_model_dir`, `use_doc_orientation_classify`, `use_doc_unwarping`, `use_textline_orientation`, `text_det_limit_side_len`, `text_detection_model_name`, `text_recognition_model_name`, `textline_orientation_model_name`, `ocr_version`, and `**kwargs`.
- Note: `device` and `paddlex_config` are **not** explicit parameters on `PaddleOCR.__init__`; they pass through `**kwargs` to the underlying PaddleX wrapper.
- Confirmed **absent**: `local_files_only`, `allow_download`, and `offline`.

## 4. Environment isolation & future model-provisioning controls

`.venv-ocr` is isolated from both existing EKOS Python environments, **but is NOT air-gapped**: `paddlex==3.8.0` includes `aistudio-sdk`, `huggingface-hub`, `modelscope`, and `requests`, and `PaddleOCR.__init__` exposes no offline-only switch.

Before running real OCR inference in a subsequent milestone:

1. **Separate model provisioning:** Download/stage approved PP-OCRv5 detection, recognition (and optional textline orientation) models out of band; record upstream version, license, and SHA-256 digests per file.
2. **Adapter policy & manifests:** Instantiate `PaddleOCRConfig` with `model_loading_policy="explicit_local_paths"`, explicit local `*_model_dir` paths, and `LocalModelManifest` records verifying SHA-256 checksums before constructing `PaddleOCREngine`.
3. **Cache control:** Point `PADDLE_PDX_CACHE_HOME` at a dedicated read-only or empty location owned by the worker account and set `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True` prior to Python startup (connectivity-probe bypass only — not a download block).
4. **Network isolation:** Enforce outbound egress blocking outside Python (container `--network=none` or Windows Firewall outbound Block rule scoped to `.venv-ocr\Scripts\python.exe` + restricted execution account, as designed in [m1-9-5b-offline-model-security.md](m1-9-5b-offline-model-security.md)) and verify zero outbound connection attempts during import, init, and inference.

## 5. Regression tests and original environment integrity

- **Original active Python (`miniconda3`, Py 3.13.11):** `pip freeze` SHA-256 `44b8c2c7c3a0acdaea685f94d10b078abc44da0643bacdf2085169d2fa8a5f5c` (`203` lines) — **`UNCHANGED: True`**.
- **Original EKOS `.venv` (Py 3.13.11):** `pip freeze` SHA-256 `8468fc85574316bc2757f9bb03b18d135b904a75a20014a11f6a9b3094509eca` (`91` lines) — **`UNCHANGED: True`**.
- **Interpreter for both suites:** `C:\Users\alena\miniconda3\python.exe` (Python 3.13.11), through the `pytest` found on `PATH`. Neither suite ran in `.venv-ocr`, which has no pytest. The PaddleOCR tests use fake backends and placeholder model files, so they do not verify real OCR inference.
- **Focused tests** (`pytest -q tide-research/tests/test_document_pilot_paddleocr.py -o cache_dir=C:\Users\alena\AppData\Local\Temp\m195c-pytest-cache --basetemp=C:\Users\alena\AppData\Local\Temp\m195c-pytest-focused`):
  - **`44 passed in 0.93s`** (exit code `0`, 0 warnings).
- **Full suite** (`pytest -q tide-research/tests -o cache_dir=C:\Users\alena\AppData\Local\Temp\m195c-pytest-cache --basetemp=C:\Users\alena\AppData\Local\Temp\m195c-pytest-full`):
  - **`479 passed, 4 skipped in 133.52s (0:02:13)`** (exit code `0`, 0 warnings).
- **Whitespace checks:** Verified clean via `git diff --check` and direct untracked-file scan.

## 6. Remaining requirements for real OCR inference

1. Approve and provision local PP-OCRv5 detection and recognition model directories with verified SHA-256 `LocalModelManifest` entries (and decide whether to make manifests mandatory).
2. *(Addressed in M1.9.5C.1 with synthetic models; still to be repeated with real model files.)* Verify `PaddleOCREngine` construction with real `paddleocr==3.8.0` and local model directories, specifically checking whether `*_model_name` or `paddlex_config` is needed alongside `lang` and `*_model_dir`, and confirming `device="cpu"` passes cleanly via `**kwargs`.
3. Enforce and test external network isolation (egress-blocked container or Windows Firewall rule + restricted account).
4. Execute real CPU OCR smoke test and reproducible CER/WER accuracy evaluation on approved fixtures.

## 7. Reproducibility notes and corrections (M1.9.5C.1)

- **Hash correction.** The `modelscope-hub` row in section 2 had lost four characters (60 of 64 hex digits). It now matches the lock file and the wheel on disk. The other 71 rows already matched. The lock file itself was never wrong.
- **How the lock was generated.** pip's dry-run `--report` produced `pip-report.json`. Its 72 `install` entries were reduced to `resolved-packages.json` (name, version, filename, URL, SHA-256, dependencies) and then to `requirements-locked.txt`, one `name==version --hash=sha256:...` line per wheel. `wheel-table.md` is the source of the table in section 2. The conversion script was not kept. M1.9.5C.1 rechecked that all three machine-readable files hold the same 72 name/version/hash entries and that the 72 wheels on disk hash to exactly those values.
- **Two pip versions.** pip `25.1.1` (base Python 3.11) resolved and downloaded the wheels. pip `24.0`, bundled by `venv`, installed them into `.venv-ocr`. Installation used `--no-deps --require-hashes --no-index`, so pip 24.0 made no resolution decisions. pip itself is not in the lock.
- **Base interpreter.** `.venv-ocr` is built on the Microsoft Store Python 3.11.9 package. The Store can update or remove that package outside this project's control, which can break the venv. A rebuild on another machine needs a CPython 3.11 x64 interpreter; a python.org build would be easier to pin but has not been tested here.
- **Wheel archive is in a temporary directory.** The wheels and lock inputs exist only under `C:\Users\alena\AppData\Local\Temp\m195c-ocr-wheels` and `...\m195c-ocr-resolve`, where routine cleanup can delete them. **Offline reproducibility requires copying both directories to durable storage.** They must not be committed to Git, and they have not been moved. Without them, a rebuild depends on PyPI still serving the same files; the hashes in section 2 would still detect any substitution.

| Lock input | SHA-256 |
| --- | --- |
| `requirements-locked.txt` | `bf484daf164f8f69b8b0e7ff6e34635bb3425da443680fe18688eb91f3b89dc4` |
| `pip-report.json` | `9ce0afa4ca40dcc9bb193582c95e7946e386879c3bb15a59cd4f7c041c0ce17e` |
| `resolved-packages.json` | `44c6beba96d5ee9b0891a50223eaa2258e4056e18fcb7f3febc28512fa27eeda` |
| `wheel-table.md` | `d602bb113304ca31243d8e3579ecb87c74db0a9c26196462b7dac912ce731e24` |

- **M1.9.4 report.** No M1.9.4 report exists in `tide-research/docs`, under that or another name, and no file there cites one, so there was no reference to correct. The OCR evaluation tooling (`ocr_evaluation.py`, its test, `ocr-evaluation-v1.json`) appears to be that milestone's work; this is inferred from its content and place in the sequence.
