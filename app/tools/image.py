"""Image tools: on-device OCR (Apple Vision), sips manipulation, and model-gated vision understanding."""
import subprocess
import tempfile
import time
from pathlib import Path

from langchain_core.tools import tool

_SIPS_FORMATS = {"png", "jpeg", "tiff", "gif", "bmp", "pdf", "ico", "pict", "qtif", "tga", "sgi", "psd"}


# --- OCR: Apple Vision, on-device, no network ---
def _ocr(path: str) -> str:
    if not Path(path).is_file():
        return f"error: file not found: {path}"

    import Quartz
    import Vision
    from Foundation import NSURL

    src = Quartz.CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(path), None)
    if not src:
        return f"error: could not read image at {path}"
    cg = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    req = Vision.VNRecognizeTextRequest.alloc().init()  # accurate recognition is the default
    handler = Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg, None)
    ok, err = handler.performRequests_error_([req], None)
    if not ok:
        return f"error: {err}"
    lines = [c[0].string() for obs in (req.results() or []) if (c := obs.topCandidates_(1))]
    return "\n".join(lines) or "(no text found)"


@tool
def ocr(path: str) -> str:
    """Extract text from an image file using on-device Apple Vision OCR (no network)."""
    return _ocr(path)


# --- sips manipulation (native; no Pillow needed for these) ---
def _derive(path: str, suffix: str, ext: str | None = None) -> str:
    p = Path(path)
    return str(p.with_name(f"{p.stem}-{suffix}{'.' + ext if ext else p.suffix}"))


def _sips(args: list[str], out: str, src: str | None = None) -> str:
    if src and not Path(src).is_file():
        return f"error: file not found: {src}"
    r = subprocess.run(["sips", *args], capture_output=True, text=True)
    return out if r.returncode == 0 else f"error: {r.stderr.strip()}"


@tool
def resize_image(path: str, max_dimension: int, out: str = "") -> str:
    """Resize an image so its longest side is max_dimension px (aspect preserved). Returns the output path."""
    out = out or _derive(path, "resized")
    return _sips(["-Z", str(int(max_dimension)), path, "--out", out], out, src=path)


@tool
def convert_image(path: str, format: str, out: str = "") -> str:
    """Convert an image to another format (png, jpeg, tiff, gif, bmp). Returns the output path."""
    fmt = format.lower().strip()
    if fmt not in _SIPS_FORMATS:
        return f"error: unsupported format '{format}'. Supported: {', '.join(sorted(_SIPS_FORMATS))}"
    out = out or _derive(path, "converted", fmt)
    return _sips(["-s", "format", fmt, path, "--out", out], out, src=path)


@tool
def rotate_image(path: str, degrees: int, out: str = "") -> str:
    """Rotate an image clockwise by degrees. Returns the output path."""
    out = out or _derive(path, "rotated")
    return _sips(["-r", str(int(degrees)), path, "--out", out], out, src=path)


@tool
def crop_image(path: str, width: int, height: int, out: str = "") -> str:
    """Crop an image to width×height px, centered. Returns the output path."""
    out = out or _derive(path, "cropped")
    return _sips(["-c", str(int(height)), str(int(width)), path, "--out", out], out, src=path)


IMAGE_TOOLS = [ocr, resize_image, convert_image, rotate_image, crop_image]


# --- Vision understanding: needs a multimodal model, built per selected model ---
def _vision(model: str, question: str, path: str) -> str:
    if not Path(path).is_file():
        return f"error: file not found: {path}"
    from ollama import Client
    from ..agent.models import is_cloud_model, CLOUD_HOST, get_api_key
    
    try:
        if is_cloud_model(model):
            client = Client(host=CLOUD_HOST, headers={"Authorization": f"Bearer {get_api_key()}"})
            real_model = model.removesuffix("-cloud")
        else:
            client = Client()
            real_model = model
            
        resp = client.chat(model=real_model, messages=[{"role": "user", "content": question, "images": [path]}])
        msg = resp["message"] if isinstance(resp, dict) else resp.message
        return (msg["content"] if isinstance(msg, dict) else msg.content) or "(no description)"
    except Exception as e:
        return f"error: {e}"


def make_vision_tools(model: str) -> list:
    """Build describe_image / look_at_screen bound to the currently selected vision model."""
    @tool
    def describe_image(path: str, question: str = "Describe this image in detail.") -> str:
        """Look at an image file and answer a question about it."""
        return _vision(model, question, path)

    @tool
    def look_at_screen(question: str = "What is currently on the screen?") -> str:
        """Capture the screen and answer a question about what's on it."""
        tmp = str(Path(tempfile.gettempdir()) / f"siri-screen-{int(time.time())}.png")
        subprocess.run(["screencapture", "-x", tmp])
        return _vision(model, question, tmp)

    return [describe_image, look_at_screen]
