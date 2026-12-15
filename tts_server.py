"""Navoiy TTS serveri. Navoiy o'rnatilgan Python muhitida ishga tushiriladi.
Model bir marta yuklanadi. Mantiq aisha-org/navoiy-tts dagi inference.py asosida.
"""
import hmac, io, json, os, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
cfg = ROOT / "config.env"
if cfg.exists():
    for line in cfg.read_text(encoding="utf-8-sig").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"'))


def need(name):
    value = os.environ.get(name, "")
    if not value or not Path(value).exists():
        sys.exit(f"config.env faylida {name} yo‘lini to‘g‘ri ko‘rsating. Hozir: '{value}'")
    return Path(value).resolve()


cosy = need("COSYVOICE_DIR")
navoiy = need("NAVOIY_DIR")
base = need("COSYVOICE_MODEL_DIR")
# Navoiy rasmiy demo namunalarida ishlatilgan CosyVoice reference prompt.
# Agar VOICE_REFERENCE alohida berilmasa, shu upstream audio avtomatik tanlanadi.
reference_value = os.environ.get("VOICE_REFERENCE", "").strip()
if reference_value:
    reference = Path(reference_value).expanduser().resolve()
else:
    candidates = [
        cosy / "asset" / "zero_shot_prompt.wav",
        cosy / "zero_shot_prompt.wav",
    ]
    reference = next((p.resolve() for p in candidates if p.is_file()), None)
    if reference is None:
        sys.exit(
            "VOICE_REFERENCE ko'rsatilmagan va CosyVoice asset/zero_shot_prompt.wav topilmadi. "
            "CosyVoice ichidagi rasmiy asset/zero_shot_prompt.wav faylini tekshiring."
        )
if not reference.is_file():
    sys.exit(f"VOICE_REFERENCE audio fayli topilmadi: {reference}")
checkpoint = navoiy / "emotion_600h_joint.pt"
api_token = os.environ.get("TTS_API_KEY", "").strip()
if not api_token:
    sys.exit("config.env faylida TTS_API_KEY maxfiy tokenini sozlang.")
if not checkpoint.exists():
    sys.exit(f"Model fayli topilmadi: {checkpoint}")

sys.path[:0] = [str(cosy / "third_party" / "Matcha-TTS"), str(cosy), str(navoiy)]
import torch
import torchaudio
from cosyvoice.cli.cosyvoice import CosyVoice2
from uztts.normalize import normalize

if not torch.cuda.is_available():
    sys.exit("Navoiy TTS uchun NVIDIA (CUDA) videokarta kerak.")

emotion_name = os.environ.get("VOICE_EMOTION", "calm").lower()
entries = json.loads((navoiy / "emotions_40h.json").read_text(encoding="utf-8"))
presets = {}
for e in entries:
    presets[e["uz"].lower()] = e
    for tag in e["tag"].replace("[", " ").replace("]", " ").split():
        presets[tag.lower()] = e
if emotion_name not in presets:
    sys.exit(f"VOICE_EMOTION noma’lum. Mavjudlari: {', '.join(sorted(presets))}")
instruction = presets[emotion_name]["instruct"].strip() + "<|endofprompt|>"

print(f"Reference audio: {reference}", flush=True)
print(f"Reference audio size: {reference.stat().st_size} bytes", flush=True)
print("Model yuklanmoqda…", flush=True)
model = CosyVoice2(str(base), load_jit=False, load_trt=False, fp16=True)
state = torch.load(checkpoint, map_location="cpu", weights_only=True)


def unwrap(value):
    if isinstance(value, dict):
        for key in ("state_dict", "model", "llm"):
            if isinstance(value.get(key), dict):
                return unwrap(value[key])
    return value


result = model.model.llm.load_state_dict(unwrap(state), strict=False)
if result.missing_keys or result.unexpected_keys:
    print("Ogohlantirish: yetishmagan", len(result.missing_keys), "ortiqcha", len(result.unexpected_keys))
model.model.llm.eval()
gpu = threading.Lock()


def synthesize(text):
    with gpu, torch.inference_mode():
        chunks = [r["tts_speech"].detach().cpu() for r in model.inference_instruct2(
            normalize(text, mode="infer"), instruction, str(reference), stream=False, speed=float(os.environ.get("VOICE_SPEED", "1.0")))]
    if not chunks:
        raise RuntimeError("Model ovoz qaytarmadi")
    buf = io.BytesIO()
    torchaudio.save(buf, torch.cat(chunks, dim=1), 24000, format="wav")
    return buf.getvalue()


class H(BaseHTTPRequestHandler):
    def reply(self, code, body, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply(200 if self.path == "/health" else 404, b"{}")

    def do_POST(self):
        try:
            if self.path != "/synthesize" or not self.headers.get("Content-Type", "").startswith("application/json"):
                return self.reply(404, b"{}")
            supplied = self.headers.get("Authorization", "")
            if not hmac.compare_digest(supplied, f"Bearer {api_token}"):
                return self.reply(401, b'{"error":"unauthorized"}')
            data = json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 8000)))
            text = str(data["text"]).strip()[:400]
            if not text:
                return self.reply(400, b"{}")
            self.reply(200, synthesize(text), "audio/wav")
        except Exception as e:
            print("Xato:", e)
            self.reply(500, b"{}")


port = int(os.environ.get("TTS_PORT", "8001"))
print(f"Navoiy TTS tayyor: http://127.0.0.1:{port}", flush=True)
ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
