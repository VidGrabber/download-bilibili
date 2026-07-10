# python3 download_playlist.py
#
# Tải toàn bộ video từ kênh Bilibili
# Hỗ trợ URL dạng:
#   https://space.bilibili.com/1343321779/upload/video
#   https://space.bilibili.com/1343321779
#   https://www.bilibili.com/video/BVxxxxxxxx  (video đơn lẻ)
#
# Yêu cầu: đã đăng nhập bilibili.com trên Safari (hoặc có cookies.txt)

import os
import re
import subprocess
import sys
import time

os.environ["PATH"] += os.pathsep + "/opt/homebrew/bin" + os.pathsep + "/usr/local/bin"

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
YTDLP_BINARY = os.path.join(SCRIPT_DIR, "yt-dlp")


# ─────────────────────────────────────────────
def find_cookies_file():
    """Tìm file cookies.txt trong thư mục script."""
    for p in [
        os.path.join(os.getcwd(), "cookies.txt"),
        os.path.join(SCRIPT_DIR, "cookies.txt"),
    ]:
        if os.path.exists(p):
            return p
    return None


def get_ytdlp_cmd():
    if os.path.exists(YTDLP_BINARY):
        return YTDLP_BINARY
    return "yt-dlp"


def normalize_bilibili_url(url: str) -> str:
    """
    Chuẩn hoá URL:
      /vi/space/xxx  →  space.bilibili.com/xxx/upload/video
      space.bilibili.com/xxx  →  space.bilibili.com/xxx/upload/video
      (video đơn) giữ nguyên
    """
    # bilibili.tv dạng /lang/space/uid
    m = re.search(r'bilibili\.tv/\w+/space/(\d+)', url)
    if m:
        return f"https://space.bilibili.com/{m.group(1)}/upload/video"

    # space.bilibili.com/uid  (không có /upload/video)
    m = re.search(r'space\.bilibili\.com/(\d+)(?:/upload/video)?', url)
    if m:
        return f"https://space.bilibili.com/{m.group(1)}/upload/video"

    return url  # giữ nguyên (video đơn / URL khác)


def build_base_cmd(ytdlp, cookies_file=None):
    """Tạo lệnh yt-dlp dùng chung cho mọi lần download."""
    cmd = [
        ytdlp,
        "--format", "bestvideo+bestaudio/best",
        "--merge-output-format", "mp4",
        "--output", "downloads/%(uploader)s/%(upload_date>%Y-%m-%d)s - %(title)s [%(id)s].%(ext)s",
        "--no-playlist",          # chỉ dùng khi tải video đơn (bị ignore khi URL là playlist)
        "--ignore-errors",
        "--no-check-certificate",
        "--impersonate", "chrome",
        "--add-headers", "Referer:https://www.bilibili.com/",
        "--no-overwrites",
        "--sleep-interval", "3",
        "--max-sleep-interval", "8",
        "--retries", "5",
        "--fragment-retries", "5",
        "--concurrent-fragments", "4",
    ]

    if cookies_file:
        cmd += ["--cookies", cookies_file]
        print(f"🍪 Dùng cookies từ file: {cookies_file}")
    else:
        # Thử auto-load từ Safari (Bilibili thường không cần login cho public video,
        # nhưng cần cookies để lấy danh sách Space)
        loaded = False
        for browser in ["safari", "firefox", "edge"]:
            test = cmd + ["--cookies-from-browser", browser,
                          "--simulate", "--quiet",
                          "https://www.bilibili.com/video/BV1xx411c7mD"]
            try:
                r = subprocess.run(test, capture_output=True, text=True, timeout=20)
                if r.returncode == 0:
                    cmd += ["--cookies-from-browser", browser]
                    print(f"🍪 Dùng cookies từ trình duyệt {browser.upper()}.")
                    loaded = True
                    break
            except Exception:
                continue

        if not loaded:
            print("⚠️  Không lấy được cookies từ trình duyệt.")
            print(f"   Hãy xuất cookies.txt (đăng nhập bilibili.com) và đặt tại: {SCRIPT_DIR}/")
            print("   Script sẽ thử tải không có cookies (có thể bị block 412).")

    return cmd


def download_space(space_url: str, cookies_file=None, limit: int = 0):
    """Tải toàn bộ video từ một kênh Bilibili Space."""
    ytdlp = get_ytdlp_cmd()
    try:
        v = subprocess.run([ytdlp, "--version"], capture_output=True, text=True)
        print(f"🔧 yt-dlp {v.stdout.strip()}")
    except Exception as e:
        print(f"❌ Không tìm thấy yt-dlp binary: {e}")
        return

    os.makedirs("downloads", exist_ok=True)

    normalized = normalize_bilibili_url(space_url)
    print(f"📺 URL kênh: {normalized}")

    # ── Bước 1: Lấy danh sách video (flat) ───────────────────────────
    print("\n📋 Đang lấy danh sách video từ kênh...")
    list_cmd = [
        ytdlp,
        "--flat-playlist",
        "--print", "%(url)s",
        "--impersonate", "chrome",
        "--add-headers", "Referer:https://www.bilibili.com/",
        "--no-check-certificate",
        "--ignore-errors",
    ]

    if cookies_file:
        list_cmd += ["--cookies", cookies_file]
    else:
        for browser in ["safari", "firefox", "edge"]:
            test = list_cmd + ["--cookies-from-browser", browser,
                               "--simulate", "--quiet",
                               "https://www.bilibili.com/video/BV1xx411c7mD"]
            try:
                r = subprocess.run(test, capture_output=True, text=True, timeout=20)
                if r.returncode == 0:
                    list_cmd += ["--cookies-from-browser", browser]
                    break
            except Exception:
                continue

    if limit > 0:
        list_cmd += ["-I", f"1:{limit}"]
        print(f"   (Giới hạn tải {limit} video đầu tiên)")

    list_cmd.append(normalized)

    # Retry nếu bị 412 block
    urls = []
    for attempt in range(1, 4):
        result = subprocess.run(list_cmd, capture_output=True, text=True)
        urls = [u.strip() for u in result.stdout.splitlines() if u.strip()]
        if urls:
            break
        if "412" in result.stderr or "blocked" in result.stderr.lower():
            wait = 30 * attempt
            print(f"   ⏳ Bị block (412), đợi {wait}s rồi thử lại (lần {attempt}/3)...")
            time.sleep(wait)
        else:
            break

    if not urls:
        print("❌ Không lấy được danh sách video.")
        if result.stderr:
            print("   Lỗi:", result.stderr[-600:])
        print()
        print("💡 Gợi ý:")
        print("   1. Đảm bảo Terminal có quyền Full Disk Access (để đọc Safari cookies)")
        print("      System Settings > Privacy & Security > Full Disk Access")
        print("   2. Hoặc xuất cookies.txt từ bilibili.com và đặt tại:")
        print(f"      {SCRIPT_DIR}/cookies.txt")
        print("   3. Thử lại sau vài phút (Bilibili có thể throttle IP)")
        return

    print(f"✅ Tìm thấy {len(urls)} video.")

    # ── Bước 2: Tải từng video ────────────────────────────────────────
    base_cmd = build_base_cmd(ytdlp, cookies_file)
    failed = []
    success = 0

    for i, url in enumerate(urls, 1):
        # Đảm bảo URL đầy đủ
        if not url.startswith("http"):
            url = f"https://www.bilibili.com/video/{url}"
        print(f"\n[{i}/{len(urls)}] {url}")
        cmd = base_cmd + [url]
        try:
            r = subprocess.run(cmd, text=True)
            if r.returncode == 0:
                success += 1
            else:
                # Nếu bị 412 thì đợi và retry 1 lần
                if r.returncode != 0:
                    print("   ⏳ Thử lại sau 15s...")
                    time.sleep(15)
                    r2 = subprocess.run(cmd, text=True)
                    if r2.returncode == 0:
                        success += 1
                    else:
                        failed.append(url)
        except KeyboardInterrupt:
            print("\n⛔ Dừng bởi người dùng.")
            break
        except Exception as e:
            print(f"❌ Lỗi: {e}")
            failed.append(url)

    # ── Kết quả ───────────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"✅ Hoàn tất! Thành công: {success}/{len(urls)} video")
    if failed:
        print(f"❌ Thất bại: {len(failed)} video")
        failed_path = os.path.join(SCRIPT_DIR, "failed.txt")
        with open(failed_path, "w") as f:
            f.write("\n".join(failed))
        print(f"   → Danh sách lưu tại: {failed_path}")
        print("   → Chạy lại script và nhập 'retry' để thử lại")


def download_single_url(url: str, cookies_file=None):
    """Tải 1 video đơn lẻ hoặc 1 playlist ngắn."""
    ytdlp = get_ytdlp_cmd()
    os.makedirs("downloads", exist_ok=True)

    base_cmd = build_base_cmd(ytdlp, cookies_file)
    # Khi tải playlist/series, bỏ --no-playlist
    cmd = [c for c in base_cmd if c != "--no-playlist"]
    cmd.append(url)

    print(f"\n🚀 Đang tải: {url}")
    try:
        subprocess.run(cmd, text=True)
    except KeyboardInterrupt:
        print("\n⛔ Dừng bởi người dùng.")


def print_instructions():
    print("=" * 62)
    print("  TẢI VIDEO BILIBILI — space.bilibili.com")
    print("=" * 62)
    print()
    print(" CÁCH DÙNG:")
    print("  • Nhập URL kênh   → tải toàn bộ video của kênh")
    print("    VD: https://space.bilibili.com/1343321779/upload/video")
    print()
    print("  • Nhập URL video  → tải 1 video đơn lẻ")
    print("    VD: https://www.bilibili.com/video/BV17JTw6XEm3")
    print()
    print("  • Nhập 'retry'    → thử lại các video đã thất bại")
    print()
    print(" COOKIES (cần thiết để lấy danh sách kênh):")
    print("  Safari: Terminal cần Full Disk Access")
    print("    System Settings > Privacy & Security > Full Disk Access")
    print("  Hoặc xuất cookies.txt từ bilibili.com:")
    print("    Chrome/Edge: extension 'Get cookies.txt LOCALLY'")
    print(f"    Lưu vào: {SCRIPT_DIR}/cookies.txt")
    print()
    print("  Nhập số để giới hạn video (VD: '20' → chỉ tải 20 video đầu)")
    print("  Nhập 0 hoặc Enter để tải tất cả")
    print("=" * 62)


# ─────────────────────────────────────────────
if __name__ == "__main__":
    print_instructions()

    cookies_file = find_cookies_file()
    if cookies_file:
        print(f"\n✅ Tìm thấy cookies: {cookies_file}")
    else:
        print(f"\n⚠️  Chưa có cookies.txt tại {SCRIPT_DIR}/")

    url_input = input("\nNhập URL (kênh hoặc video): ").strip()

    if not url_input:
        print("❌ Không nhập URL.")
        sys.exit(0)

    # Retry mode
    if url_input.lower() == "retry":
        failed_path = os.path.join(SCRIPT_DIR, "failed.txt")
        if not os.path.exists(failed_path):
            print("❌ Không tìm thấy failed.txt")
            sys.exit(0)
        with open(failed_path) as f:
            retry_urls = [l.strip() for l in f if l.strip()]
        print(f"🔁 Thử lại {len(retry_urls)} video...")
        ytdlp = get_ytdlp_cmd()
        base = build_base_cmd(ytdlp, cookies_file)
        for url in retry_urls:
            print(f"\n▶ {url}")
            subprocess.run(base + [url], text=True)
        sys.exit(0)

    # Hỏi giới hạn số video (chỉ áp dụng cho space)
    limit = 0
    is_space = re.search(r'space\.bilibili\.com/\d+', url_input) or \
               re.search(r'bilibili\.tv/\w+/space/\d+', url_input)

    if is_space:
        limit_input = input("Giới hạn số video (Enter = tất cả): ").strip()
        try:
            limit = int(limit_input)
        except ValueError:
            limit = 0

    # Phân loại và tải
    if is_space:
        download_space(url_input, cookies_file=cookies_file, limit=limit)
    else:
        download_single_url(url_input, cookies_file=cookies_file)
