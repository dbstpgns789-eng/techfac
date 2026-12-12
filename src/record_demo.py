"""presentation/demo.html을 30fps 프레임 단위로 찍어 presentation/demo.mp4로 만든다.

python -X utf8 src/record_demo.py [초]

화면은 seek(t)로 그 시점을 그리므로 실시간 재생과 달리 프레임이 빠지지 않는다.
인코딩은 imageio_ffmpeg에 들어 있는 ffmpeg(libx264, yuv420p, faststart)를 쓴다. 덱 표지용 정지 화면도 함께 저장한다.
"""
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "presentation"
FPS = 30


def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 90
    url = (OUT / "demo.html").resolve().as_uri() + "?record=1"
    ff = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "image2pipe",
                           "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "slow",
                           "-crf", "18", "-vf", "scale=in_range=pc:out_range=tv,format=yuv420p", "-color_range", "tv", "-movflags", "+faststart", str(OUT / "demo.mp4")],
                          stdin=subprocess.PIPE)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        page.evaluate("document.fonts.ready")
        for i in range(int(seconds * FPS)):
            page.evaluate(f"seek({i / FPS})")
            ff.stdin.write(page.screenshot(type="jpeg", quality=95))
            if i % (FPS * 10) == 0:
                print(f"{i / FPS:.0f}s", flush=True)
        for t, name in ((71.5, "demo_poster.png"), (88, "demo_end.png")):
            page.evaluate(f"seek({t})")
            page.screenshot(path=str(OUT / name))
        browser.close()
    ff.stdin.close()
    ff.wait()
    if errors:
        raise SystemExit(f"page errors: {errors}")
    print("demo.mp4", (OUT / "demo.mp4").stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
