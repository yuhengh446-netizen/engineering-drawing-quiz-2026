"""I/O adapter for the unchanged TEST3.16 executable."""
import configparser
import io
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from drawing_engine.numbering import question_identity

BASE_DIR = Path(__file__).resolve().parent.parent
ALGORITHM_ROOT = Path(os.getenv("DRAWING_ALGORITHM_ROOT", BASE_DIR / "TEST3.16")).resolve()
ENGINE_EXE = Path(os.getenv("DRAWING_ENGINE_EXE", Path(__file__).parent / "bin" / "Review_System.exe")).resolve()
TEMPLATE_ROOT = Path(os.getenv("DRAWING_TEMPLATE_ROOT", BASE_DIR / "template" / "template")).resolve()
CHAPTER6_TEMPLATES = TEMPLATE_ROOT / "6答案" / "template"
CHAPTER6_CONFIG = Path(__file__).with_name("chapter6.ini")
JOB_ROOT = Path(os.getenv("DRAWING_JOB_ROOT", Path(tempfile.gettempdir()) / "mechanical-drawing-jobs")).resolve()
TIMEOUT_SECONDS = max(5, int(os.getenv("DRAWING_TIMEOUT_SECONDS", "45")))
VALID_SCORES = {65, 75, 85, 95}


def valid_image(payload):
    try:
        with Image.open(io.BytesIO(payload)) as img:
            if img.format not in {"PNG", "JPEG"} or not (64 <= img.width <= 12000 and 64 <= img.height <= 12000):
                return False
            if img.width * img.height > 40_000_000:
                return False
            img.verify()
        with Image.open(io.BytesIO(payload)) as img:
            img.load()
        return True
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
        return False


def grading_config():
    config = configparser.ConfigParser()
    config.read([ALGORITHM_ROOT / "config.ini", CHAPTER6_CONFIG], encoding="ascii")
    return config


def mapping_for(question):
    identity = question_identity(question)
    if not identity:
        return None
    topic_id, sub_id = identity["topic_id"], identity["sub_id"]
    layout = grading_config().getint("Topic Num", topic_id, fallback=0)
    # In the original algorithm mode 3 rotates a two-question page by 90 degrees.
    if not 1 <= sub_id <= {2: 2, 3: 2, 4: 4}.get(layout, 0):
        return None
    template_root = CHAPTER6_TEMPLATES if topic_id.startswith("6-") else TEMPLATE_ROOT
    return {**identity, "template_path": str(template_root / topic_id / f"{topic_id}.jpg")}


def engine_env():
    env = os.environ.copy()
    extra = env.get("DRAWING_RUNTIME_PATH", "")
    env["PATH"] = str(ENGINE_EXE.parent) + os.pathsep + extra + os.pathsep + env.get("PATH", "")
    # Each isolated worker stays within a predictable CPU budget.
    env["OPENCV_FOR_THREADS_NUM"] = "2"
    return env


def probe_runtime():
    if not ENGINE_EXE.is_file():
        return {"runtime_ready": False, "runtime_error": "批改程序尚未构建，请运行 drawing_engine/build.ps1"}
    try:
        # main exits -1 with its usage message when no arguments are given.
        result = subprocess.run([str(ENGINE_EXE)], capture_output=True, timeout=5,
                                env=engine_env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ready = (result.returncode in (-1, 255, 4294967295) and bool(result.stdout)
                 and (ALGORITHM_ROOT / "config.ini").is_file())
        return {"runtime_ready": ready,
                "runtime_error": None if ready else f"批改程序启动失败（退出码 0x{result.returncode & 0xffffffff:08X}）"}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"runtime_ready": False, "runtime_error": f"批改程序无法启动：{exc}"}


def run(question, payload, original_filename="drawing.png"):
    mapping = mapping_for(question)
    if not mapping:
        return {"status": "failed", "error": "题目未配置有效的算法题号和子题号"}
    runtime = probe_runtime()
    if not runtime["runtime_ready"]:
        return {"status": "failed", "error": runtime["runtime_error"]}
    template_path = Path(mapping["template_path"])
    if not template_path.is_file():
        return {"status": "failed", "error": "本题缺少批改模板，请联系老师"}
    # Win32 ANSI INI APIs and OpenCV must receive short ASCII paths.
    if not str(JOB_ROOT).isascii() or len(str(JOB_ROOT)) > 150:
        return {"status": "failed", "error": "请将 DRAWING_JOB_ROOT 设置为较短的英文路径"}
    started = time.perf_counter()
    try:
        JOB_ROOT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="job-", dir=JOB_ROOT) as temp:
            job = Path(temp)
            templates = job / "templates"
            topic_dir = templates / mapping["topic_id"]
            topic_dir.mkdir(parents=True)
            shutil.copyfile(template_path, topic_dir / template_path.name)
            with (job / "config.ini").open("w", encoding="ascii") as config_file:
                grading_config().write(config_file, space_around_delimiters=False)
            result_dir = job / "result"
            result_dir.mkdir()
            suffix = ".png" if payload.startswith(b"\x89PNG") else ".jpg"
            input_path = job / ("input" + suffix)
            input_path.write_bytes(payload)
            ini = job / "Directory.ini"
            ini.write_text(f"[Template Directory]\ntempDir={templates}\n[Save Directory]\nsaveDir={result_dir}\n", encoding="ascii")
            result = subprocess.run(
                [str(ENGINE_EXE), mapping["topic_id"], str(mapping["sub_id"]), str(ini), str(input_path)],
                cwd=job, env=engine_env(), capture_output=True, timeout=TIMEOUT_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            output = result_dir / f"{mapping['topic_id']}_input_result.jpg"
            score_ini = result_dir / f"{mapping['topic_id']}_input_result.ini"
            scores = configparser.ConfigParser()
            scores.read(score_ini, encoding="ascii")
            score = scores.getint("Score", "points", fallback=-1)
            if result.returncode or score not in VALID_SCORES or not output.is_file():
                return {"status": "failed", "error": "未能完成批改。请上传对应小题的清晰扫描图，保持方向正确并保留完整边框；不要上传整页或其他题目的图片。",
                        "elapsed_ms": int((time.perf_counter() - started) * 1000)}
            image = output.read_bytes()
            if not valid_image(image):
                return {"status": "failed", "error": "批改结果图片无效，请重试"}
            return {"status": "completed", "score": score, "result_data": image,
                    "elapsed_ms": int((time.perf_counter() - started) * 1000),
                    "algorithm_version": "TEST3.16 / OpenCV 4.9.0"}
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "error": f"批改超过 {TIMEOUT_SECONDS} 秒，请检查图片后重试",
                "elapsed_ms": TIMEOUT_SECONDS * 1000}
    except (OSError, ValueError, configparser.Error):
        return {"status": "failed", "error": "批改服务暂时不可用，请稍后重试或联系老师"}
