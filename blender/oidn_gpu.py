"""
Denoise lightmaps with Intel Open Image Denoise 2, using the copy bundled with the bpy module.

bpy ships OIDN 2.x with CUDA, HIP and SYCL devices, so the RTLightmap filter can run on the GPU.
The pip `oidn` package is OIDN 1.x and CPU only; it is kept as a fallback.

    from oidn_gpu import denoise_lightmap
    out = denoise_lightmap(float32_rgb_array)          # (h, w, 3), returns the same shape

Device choice: OIDN_DEVICE env var (cuda, hip, sycl, cpu, default); otherwise the best GPU, then CPU.
Import bpy before this module (bpy's folder holds the DLLs and their TBB).
"""
import ctypes, os, sys
import numpy as np

_TYPES = {"default": 0, "cpu": 1, "sycl": 2, "cuda": 3, "hip": 4, "metal": 5}
_FORMAT_FLOAT3 = 3     # OIDN_FORMAT_FLOAT3
_lib = None
_dev = None
_dev_name = None


def _load():
    global _lib
    if _lib is not None:
        return _lib
    import bpy  # noqa: F401  (makes sure bpy and its TBB are loaded)
    # bpy.__file__ points into bpy/<ver>/scripts/modules; the shared libraries sit in the package root
    d = os.path.dirname(bpy.__file__)
    while not any(f.startswith(("OpenImageDenoise", "libOpenImageDenoise")) for f in os.listdir(d)):
        up = os.path.dirname(d)
        if up == d:
            raise FileNotFoundError("OpenImageDenoise library not found next to bpy")
        d = up
    if hasattr(os, "add_dll_directory"):
        os.add_dll_directory(d)
    name = {"win32": "OpenImageDenoise.dll", "darwin": "libOpenImageDenoise.dylib"}.get(sys.platform)
    if name is None:
        cands = [f for f in os.listdir(d) if f.startswith("libOpenImageDenoise.so")]
        name = sorted(cands)[0] if cands else "libOpenImageDenoise.so"
    lib = ctypes.CDLL(os.path.join(d, name))
    P, I, S = ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t
    sig = {
        "oidnNewDevice": ([I], P), "oidnCommitDevice": ([P], None), "oidnReleaseDevice": ([P], None),
        "oidnGetDeviceError": ([P, ctypes.POINTER(ctypes.c_char_p)], I),
        "oidnNewBuffer": ([P, S], P), "oidnReleaseBuffer": ([P], None),
        "oidnWriteBuffer": ([P, S, S, P], None), "oidnReadBuffer": ([P, S, S, P], None),
        "oidnNewFilter": ([P, ctypes.c_char_p], P), "oidnReleaseFilter": ([P], None),
        "oidnSetFilterImage": ([P, ctypes.c_char_p, P, I, S, S, S, S, S], None),
        "oidnSetFilterBool": ([P, ctypes.c_char_p, ctypes.c_bool], None),
        "oidnSetFilterInt": ([P, ctypes.c_char_p, I], None),
        "oidnCommitFilter": ([P], None), "oidnExecuteFilter": ([P], None),
    }
    for fn, (args, res) in sig.items():
        f = getattr(lib, fn); f.argtypes = args; f.restype = res
    _lib = lib
    return lib


def _err(lib, dev):
    msg = ctypes.c_char_p()
    code = lib.oidnGetDeviceError(dev, ctypes.byref(msg))
    return (code, msg.value.decode() if msg.value else "") if code else None


def device():
    """Create (once) and return (handle, name) of the OIDN device to use."""
    global _dev, _dev_name
    if _dev is not None:
        return _dev, _dev_name
    lib = _load()
    want = os.environ.get("OIDN_DEVICE", "").lower()
    order = [want] if want else ["cuda", "hip", "sycl", "metal", "cpu"]
    for name in order:
        dev = lib.oidnNewDevice(_TYPES.get(name, 0))
        if not dev:
            continue
        lib.oidnCommitDevice(dev)
        if _err(lib, dev) is None:
            _dev, _dev_name = dev, name
            return dev, name
        lib.oidnReleaseDevice(dev)
    raise RuntimeError("no OIDN device could be created")


_lightmap_filter_ok = True


def denoise_lightmap(arr):
    """Denoise a float RGB lightmap (h, w, 3). Uses the RTLightmap filter when this OIDN build has its
    weights; Blender's build only ships the RT weights, so it falls back to the RT filter in HDR mode,
    which measures within ~15% of RTLightmap on synthetic lightmaps. Data goes through device buffers,
    so it works on GPUs that cannot read host memory."""
    global _lightmap_filter_ok
    if _lightmap_filter_ok:
        try:
            return _run(arr, b"RTLightmap")
        except RuntimeError as e:
            if "unsupported" not in str(e):
                raise
            _lightmap_filter_ok = False
    return _run(arr, b"RT", hdr=True)


def filter_name():
    return "RTLightmap" if _lightmap_filter_ok else "RT (hdr)"


def _run(arr, kind, hdr=False):
    lib = _load()
    dev, _ = device()
    src = np.ascontiguousarray(arr, dtype=np.float32)
    h, w, _c = src.shape
    nbytes = src.nbytes
    bin_ = lib.oidnNewBuffer(dev, nbytes)
    bout = lib.oidnNewBuffer(dev, nbytes)
    lib.oidnWriteBuffer(bin_, 0, nbytes, src.ctypes.data)
    flt = lib.oidnNewFilter(dev, kind)
    lib.oidnSetFilterImage(flt, b"color", bin_, _FORMAT_FLOAT3, w, h, 0, 0, 0)
    lib.oidnSetFilterImage(flt, b"output", bout, _FORMAT_FLOAT3, w, h, 0, 0, 0)
    if hdr:
        lib.oidnSetFilterBool(flt, b"hdr", True)
    lib.oidnCommitFilter(flt)
    lib.oidnExecuteFilter(flt)
    e = _err(lib, dev)
    out = np.empty_like(src)
    if e is None:
        lib.oidnReadBuffer(bout, 0, nbytes, out.ctypes.data)
    lib.oidnReleaseFilter(flt); lib.oidnReleaseBuffer(bin_); lib.oidnReleaseBuffer(bout)
    if e is not None:
        raise RuntimeError(f"OIDN error {e[0]}: {e[1]}")
    return out


if __name__ == "__main__":
    import time
    rng = np.random.default_rng(1)
    img = (np.linspace(0, 1, 1024)[None, :, None] * np.ones((1024, 1024, 3))).astype(np.float32)
    noisy = np.clip(img + rng.normal(0, 0.2, img.shape), 0, None).astype(np.float32)
    for name in ("cuda", "cpu"):
        os.environ["OIDN_DEVICE"] = name
        _dev = None
        t = time.time(); out = denoise_lightmap(noisy); dt = time.time() - t
        t = time.time(); out = denoise_lightmap(noisy); dt2 = time.time() - t
        print(f"{device()[1]} {filter_name()}: first {dt:.2f}s, warm {dt2:.2f}s, error before {np.abs(noisy-img).mean():.3f} after {np.abs(out-img).mean():.3f}")
