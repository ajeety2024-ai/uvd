"""
================================================================================
UVD (Universal Video Downloader) - Proprietary Software
Copyright (c) 2026 Ajeet Yadav. All Rights Reserved.
Author / Creator: Ajeet Yadav
Licensed exclusively to genuine users. Reverse engineering, decompilation,
unauthorized copying, rebranding, or redistribution is strictly prohibited.
================================================================================
"""

import os
import re
import sys
import json
import uuid
import time
import shutil
import asyncio
import hashlib
from html import unescape
from html.parser import HTMLParser
import sqlite3
import subprocess
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, HTTPException, Request, BackgroundTasks
from fastapi.responses import JSONResponse, FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import imageio_ffmpeg
import threading

# Prevent WebView2 / Chromium screen flickering and blinking on Windows laptops (AMD Radeon / Intel Iris)
if sys.platform == "win32":
    existing_args = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
    flags = "--disable-gpu-compositing --disable-direct-composition --disable-features=CalculateNativeWinOcclusion"
    if flags not in existing_args:
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"{existing_args} {flags}".strip()

# Asynchronous non-blocking background pre-warming of yt_dlp for instant startup
def _warmup_ytdlp():
    try:
        import yt_dlp
    except Exception:
        pass

threading.Thread(target=_warmup_ytdlp, daemon=True).start()

# Hidden Digital Watermark & Cryptographic Author Signature
UVD_SECURITY_SIGNATURE = {
    "software": "UVD - Universal Video Downloader",
    "version": "2.1.0",
    "creator": "Ajeet Yadav",
    "copyright": "(c) 2026 Ajeet Yadav. All Rights Reserved.",
    "hash": "7f83b1657ff1fc53b92dc18148a1d65dfc2d4b1fa3d677284addd200126d9069_ajeet_yadav_uvd"
}

# Paths, Settings & Version
BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

APP_VERSION = "2.1.0"
APP_NAME = "UVD - Universal Video Downloader"
DEFAULT_UPDATE_URL = "https://raw.githubusercontent.com/ajeet-yadav/uvd-updates/main/version.json"

APP_DATA_DIR = Path.home() / ".omnidownloader"
APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = APP_DATA_DIR / "app_settings.json"
DEFAULT_SETTINGS = {
    "download_dir": str(Path.home() / "Downloads" / "UVD Downloader"),
    "auto_clipboard": True,
    "auto_shutdown": False,
    "download_subtitles": False,
    "embed_thumbnail": True,
    "turbo_download": True,
    "auto_check_updates": True,
    "update_url": DEFAULT_UPDATE_URL
}

def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            merged = DEFAULT_SETTINGS.copy()
            merged.update(data)
            # Automatic migration: if old download_dir contains OmniDownloader, migrate to UVD Downloader
            if "download_dir" in merged and "omnidownloader" in str(merged["download_dir"]).lower():
                merged["download_dir"] = re.sub(r'OmniDownloader', 'UVD Downloader', str(merged["download_dir"]), flags=re.IGNORECASE)
                try:
                    save_settings(merged)
                except Exception:
                    pass
            return merged
        except Exception:
            pass
    return DEFAULT_SETTINGS.copy()

def save_settings(data: dict):
    try:
        SETTINGS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print("Failed to save settings", e)

def get_download_dir() -> Path:
    settings = load_settings()
    target_path = settings.get("download_dir") or str(Path.home() / "Downloads" / "UVD Downloader")
    target = Path(target_path)
    try:
        target.mkdir(parents=True, exist_ok=True)
    except Exception:
        target = Path.home() / "Downloads" / "UVD Downloader"
        target.mkdir(parents=True, exist_ok=True)
    return target

# Auto-migrate existing downloaded files from Downloads/OmniDownloader to Downloads/UVD Downloader
try:
    _old_dl = Path.home() / "Downloads" / "OmniDownloader"
    _new_dl = Path.home() / "Downloads" / "UVD Downloader"
    _new_dl.mkdir(parents=True, exist_ok=True)
    if _old_dl.exists() and _old_dl.is_dir():
        for _f in _old_dl.glob("*"):
            if _f.is_file():
                _dest = _new_dl / _f.name
                if not _dest.exists():
                    try:
                        _f.rename(_dest)
                    except Exception:
                        pass
except Exception:
    pass

def parse_time_str(t_str: Optional[str]) -> Optional[float]:
    if not t_str:
        return None
    try:
        parts = list(map(float, str(t_str).strip().split(':')))
        if len(parts) == 1:
            return parts[0]
        elif len(parts) == 2:
            return parts[0] * 60 + parts[1]
        elif len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
    except Exception:
        pass
    return None

DOWNLOAD_DIR = get_download_dir()

TEMP_DIR = APP_DATA_DIR / "temp"
TEMP_DIR.mkdir(parents=True, exist_ok=True)

PLAYLISTS_DB = APP_DATA_DIR / "saved_playlists.json"
if not PLAYLISTS_DB.exists():
    PLAYLISTS_DB.write_text("{}", encoding="utf-8")

METADATA_DB = APP_DATA_DIR / "downloads_metadata.json"
if not METADATA_DB.exists():
    METADATA_DB.write_text("{}", encoding="utf-8")

ACTIVE_TASKS_DB = APP_DATA_DIR / "active_tasks.json"
if not ACTIVE_TASKS_DB.exists():
    ACTIVE_TASKS_DB.write_text("{}", encoding="utf-8")

def load_active_tasks() -> Dict[str, Any]:
    if ACTIVE_TASKS_DB.exists():
        try:
            return json.loads(ACTIVE_TASKS_DB.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}

def save_active_tasks(tasks: Dict[str, Any]):
    try:
        ACTIVE_TASKS_DB.write_text(json.dumps(tasks, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print("Failed to save active tasks", e)

def record_active_task(task_id: str, data: Dict[str, Any]):
    tasks = load_active_tasks()
    if task_id in tasks:
        tasks[task_id].update(data)
    else:
        tasks[task_id] = data
    save_active_tasks(tasks)

def remove_active_task(task_id: str):
    tasks = load_active_tasks()
    if task_id in tasks:
        del tasks[task_id]
        save_active_tasks(tasks)

# FFmpeg path
try:
    FFMPEG_PATH = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG_PATH = None

if not FFMPEG_PATH or not os.path.exists(str(FFMPEG_PATH)):
    FFMPEG_PATH = shutil.which("ffmpeg")

def ensure_mobile_compatible_mp4(file_path: str) -> str:
    """Ensures the MP4 video is 100% playable in native Android Gallery and iOS Photos.
    If the video is encoded in AV1 (av01) or VP9 (vp09/vp9) or uses non-standard pixel formats,
    native Android MediaCodec displays a black screen with audio only.
    This helper detects and ensures standard H.264 (yuv420p) + AAC with +faststart."""
    ffmpeg_exe = FFMPEG_PATH or shutil.which("ffmpeg")
    if not ffmpeg_exe or not os.path.exists(file_path) or not file_path.lower().endswith(".mp4"):
        return file_path

    try:
        probe_cmd = [str(ffmpeg_exe), "-i", str(file_path)]
        res = subprocess.run(probe_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore", timeout=15)
        output = res.stderr or ""

        is_h264 = False
        is_yuv420p = False
        is_aac = False
        has_video = False
        has_audio = False

        for line in output.splitlines():
            if "Stream #" in line:
                l_lower = line.lower()
                if "video:" in l_lower:
                    has_video = True
                    if any(c in l_lower for c in ["h264", "avc1"]):
                        is_h264 = True
                    if "yuv420p" in l_lower and "yuv420p10" not in l_lower:
                        is_yuv420p = True
                if "audio:" in l_lower:
                    has_audio = True
                    if any(c in l_lower for c in ["aac", "mp4a"]):
                        is_aac = True

        if not has_video:
            return file_path

        # If already standard 8-bit H.264 video (yuv420p) and AAC audio (or no audio), it's 100% gallery ready
        if is_h264 and is_yuv420p and (is_aac or not has_audio):
            return file_path

        temp_out = file_path + ".compat.mp4"

        if is_h264 and is_yuv420p:
            # Video is already H.264! Just copy video stream and convert audio to AAC with faststart
            conv_cmd = [
                str(ffmpeg_exe), "-y", "-i", str(file_path),
                "-c:v", "copy",
                "-c:a", "aac" if (has_audio and not is_aac) else "copy",
                "-movflags", "+faststart",
                temp_out
            ]
            proc = subprocess.run(conv_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
        else:
            # Video is VP9, AV1, or non-standard pixel format!
            # Must transcode to H.264 (yuv420p) for Android Gallery hardware decoder.
            # Using -preset ultrafast -crf 23 ensures very fast encoding without blocking.
            conv_cmd = [
                str(ffmpeg_exe), "-y", "-i", str(file_path),
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-c:a", "aac" if (has_audio and not is_aac) else "copy",
                "-movflags", "+faststart",
                temp_out
            ]
            proc = subprocess.run(conv_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)

        if proc.returncode == 0 and os.path.exists(temp_out) and os.path.getsize(temp_out) > 0:
            os.replace(temp_out, file_path)
        elif os.path.exists(temp_out):
            try:
                os.remove(temp_out)
            except Exception:
                pass
    except Exception as e:
        print(f"Error ensuring mobile compatibility for {file_path}: {e}")

    return file_path

COOKIES_FILE = APP_DATA_DIR / "cookies.txt"

def auto_extract_firefox_cookies() -> bool:
    """Auto extracts YouTube cookies from Firefox if present."""
    try:
        appdata = os.environ.get('APPDATA', '')
        if not appdata:
            return False
        ff_profiles = list(Path(appdata).glob('Mozilla/Firefox/Profiles/*/cookies.sqlite'))
        for p in ff_profiles:
            temp_db = APP_DATA_DIR / "temp_ff.sqlite"
            shutil.copyfile(p, temp_db)
            conn = sqlite3.connect(temp_db)
            c = conn.cursor()
            c.execute("SELECT host, name, value, path, expiry, isSecure, isHttpOnly FROM moz_cookies WHERE host LIKE '%youtube.com%' OR host LIKE '%google.com%'")
            rows = c.fetchall()
            conn.close()
            if temp_db.exists():
                temp_db.unlink()
                
            if len(rows) > 0:
                lines = ['# Netscape HTTP Cookie File', '# https://curl.haxx.se/rfc/cookie_spec.html', '# Auto-generated from Firefox', '']
                for host, name, val, path, expiry, is_sec, is_http in rows:
                    include_subdomain = 'TRUE' if host.startswith('.') else 'FALSE'
                    secure_str = 'TRUE' if is_sec else 'FALSE'
                    exp_sec = expiry or int(time.time() + 31536000)
                    lines.append(f'{host}\t{include_subdomain}\t{path}\t{secure_str}\t{exp_sec}\t{name}\t{val}')
                
                COOKIES_FILE.write_text('\n'.join(lines), encoding='utf-8')
                return True
    except Exception as e:
        pass
    return False

def get_base_ydl_opts() -> dict:
    """Returns baseline yt-dlp configuration with JS runtime and auto cookies detection."""
    opts = {
        'quiet': True,
        'no_warnings': True,
        # Universal mobile & desktop compatibility:
        # Prioritize standard H.264 (avc1) video and AAC (m4a) audio in MP4 container for 100% Android Gallery & iOS compatibility
        'format_sort': ['vcodec:h264', 'res', 'acodec:m4a', 'vcodec:avc', 'acodec:aac'],
    }
    if FFMPEG_PATH:
        opts['ffmpeg_location'] = FFMPEG_PATH

    # Check for available cookies.txt
    # Check for available cookies.txt or try auto-extract
    possible_cookies = [
        COOKIES_FILE,
        APP_DATA_DIR / "youtube_cookies.txt",
        Path.home() / "Downloads" / "cookies.txt",
        Path.home() / "Desktop" / "cookies.txt"
    ]
    
    found_cookie = None
    for cp in possible_cookies:
        if cp.exists() and cp.stat().st_size > 0:
            opts['cookiefile'] = str(cp)
            found_cookie = str(cp)
            break

    if not found_cookie:
        if auto_extract_firefox_cookies():
            found_cookie = str(COOKIES_FILE)

    if found_cookie:
        opts['cookiefile'] = found_cookie

    return opts



app = FastAPI(
    title="UVD - Universal Video Downloader API",
    description="Universal Social Media Video & Audio Downloader with Thumbnail Tracking",
    version=APP_VERSION
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DOWNLOAD_TASKS: Dict[str, Dict[str, Any]] = {}
DOWNLOAD_LOCK = threading.RLock()
LIVE_DOWNLOAD_WORKERS = set()


class DownloadInterrupted(Exception):
    pass


def check_download_control(task_id: str):
    if DOWNLOAD_TASKS[task_id]["status"] in {"pausing", "cancelled"}:
        raise DownloadInterrupted()


def partial_files_for(task: dict):
    stem = task.get("file_stem")
    if stem:
        for path in get_download_dir().glob(f"{stem}*.*"):
            if path.suffix.lower() in {".part", ".ytdl", ".tmp"}:
                yield path

# Recover active tasks from disk and mark incomplete tasks as paused
try:
    _initial_tasks = load_active_tasks()
    for _tid, _tinfo in _initial_tasks.items():
        if _tinfo.get("status") in ["downloading", "starting", "processing", "pausing"]:
            _tinfo["status"] = "paused"
            _tinfo["speed_str"] = "Paused / Interrupted"
        DOWNLOAD_TASKS[_tid] = _tinfo.copy()
    save_active_tasks(_initial_tasks)
except Exception as e:
    print("Error recovering active tasks:", e)

import auth_system
import security_guard

@app.get("/api/version")
async def get_app_version():
    """Returns application version and name."""
    return {"version": APP_VERSION, "name": APP_NAME}

@app.get("/api/network-info")
async def get_network_info():
    """Returns local LAN IP for easy Android mobile connection."""
    import socket
    ip = "127.0.0.1"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    return {
        "local_ip": ip,
        "port": 8999,
        "mobile_url": f"http://{ip}:8999"
    }

@app.get("/api/security/verification")
async def get_security_verification():
    """Returns cryptographic creator authorship and legal ownership validation."""
    return {
        "success": True,
        "valid": security_guard.verify_system_integrity(),
        "ownership": security_guard.get_ownership_metadata()
    }

class InfoRequest(BaseModel):
    url: str

class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str

class LoginRequest(BaseModel):
    email: str
    password: str

class StartDownloadRequest(BaseModel):
    url: str
    task_id: Optional[str] = None
    format_id: str = "best"
    is_audio: bool = False
    title: Optional[str] = None
    quality_label: Optional[str] = None
    thumbnail: Optional[str] = None
    duration: Optional[str] = None
    uploader: Optional[str] = None
    playlist_id: Optional[str] = None
    video_id: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    download_subtitles: Optional[bool] = False

class SettingsUpdateRequest(BaseModel):
    download_dir: Optional[str] = None
    auto_clipboard: Optional[bool] = None
    auto_shutdown: Optional[bool] = None
    download_subtitles: Optional[bool] = None
    auto_check_updates: Optional[bool] = None
    update_url: Optional[str] = None

class CheckUpdateRequest(BaseModel):
    update_url: Optional[str] = None

class OpenLinkRequest(BaseModel):
    url: str

class ShutdownRequest(BaseModel):
    cancel: bool = False

class SavePlaylistStateRequest(BaseModel):
    playlist_id: str
    data: Dict[str, Any]

def detect_platform(url: str) -> Dict[str, str]:
    url_lower = url.lower()
    if "youtube.com" in url_lower or "youtu.be" in url_lower:
        return {"name": "YouTube", "icon": "youtube", "color": "#FF0000"}
    elif "instagram.com" in url_lower:
        return {"name": "Instagram", "icon": "instagram", "color": "#E1306C"}
    elif "facebook.com" in url_lower or "fb.watch" in url_lower:
        return {"name": "Facebook", "icon": "facebook", "color": "#1877F2"}
    elif "tiktok.com" in url_lower:
        return {"name": "TikTok", "icon": "tiktok", "color": "#00F2FE"}
    elif "twitter.com" in url_lower or "x.com" in url_lower:
        return {"name": "X (Twitter)", "icon": "twitter", "color": "#1DA1F2"}
    elif "reddit.com" in url_lower:
        return {"name": "Reddit", "icon": "reddit", "color": "#FF4500"}
    elif "pinterest.com" in url_lower or "pin.it" in url_lower:
        return {"name": "Pinterest", "icon": "pinterest", "color": "#BD081C"}
    elif "threads.net" in url_lower:
        return {"name": "Threads", "icon": "threads", "color": "#000000"}
    elif "twitch.tv" in url_lower:
        return {"name": "Twitch", "icon": "twitch", "color": "#9146FF"}
    elif "soundcloud.com" in url_lower:
        return {"name": "SoundCloud", "icon": "soundcloud", "color": "#FF5500"}
    elif "vimeo.com" in url_lower:
        return {"name": "Vimeo", "icon": "vimeo", "color": "#1AB7EA"}
    elif "linkedin.com" in url_lower:
        return {"name": "LinkedIn", "icon": "linkedin", "color": "#0A66C2"}
    
    try:
        parsed = urllib.parse.urlparse(url)
        domain = parsed.netloc.replace("www.", "").capitalize()
        if domain:
            return {"name": f"{domain} (Web)", "icon": "globe", "color": "#6366F1"}
    except Exception:
        pass

    return {"name": "Universal Web Video", "icon": "video", "color": "#6366F1"}

MP3_BITRATES = (320, 192, 128)


def mp3_bitrate(format_id: str) -> int:
    return next((rate for rate in MP3_BITRATES if format_id == f"mp3-{rate}"), 320)


class MediaTitleParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.social_titles = {}

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            values = dict(attrs)
            name = values.get("property") or values.get("name")
            if name in {"og:title", "twitter:title"} and values.get("content"):
                self.social_titles[name] = values["content"]


def is_imdb_video(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    return parsed.hostname in {"imdb.com", "www.imdb.com", "m.imdb.com"} and bool(
        re.match(r"^/(?:video/(?:imdb/)?|videoplayer/)vi\d+(?:/|$)", parsed.path)
    )


def sniff_generic_web_media(url: str) -> Optional[Dict[str, Any]]:
    """
    Scans a generic web page or movie site for HTML5 video tags, M3U8 streams,
    MPD manifests, embedded IFrames, and direct video links when standard extraction fails.
    """
    clean_url = url.strip()
    if not clean_url:
        return None

    # Direct Video Stream URL Detection (.m3u8, .mpd, .mp4, etc.)
    if re.search(r'\.(m3u8|mpd|mp4|webm|mkv|mov|avi)(\?.*)?$', clean_url, re.IGNORECASE):
        ext = 'mp4'
        if '.m3u8' in clean_url.lower(): ext = 'm3u8'
        elif '.mpd' in clean_url.lower(): ext = 'mpd'
        
        parsed = urllib.parse.urlparse(clean_url)
        site_name = parsed.netloc.replace('www.', '').capitalize() or "Web Video"
        file_stem = Path(parsed.path).stem or "Direct Stream"
        
        return {
            "title": f"{site_name} - {file_stem}",
            "stream_url": clean_url,
            "is_direct": True,
            "ext": ext,
            "site_name": site_name
        }

    # Handle IMDb specific URLs by converting to embed page URL for stream extraction
    fetch_target_url = clean_url
    if is_imdb_video(clean_url) and "/embed" not in clean_url.lower():
        imdb_id_match = re.search(r'(vi\d+)', clean_url, re.IGNORECASE)
        if imdb_id_match:
            fetch_target_url = f"https://www.imdb.com/video/imdb/{imdb_id_match.group(1)}/imdb/embed"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }
    parsed = urllib.parse.urlparse(fetch_target_url)
    if parsed.netloc:
        headers["Referer"] = f"{parsed.scheme}://{parsed.netloc}/"

    try:
        req = urllib.request.Request(fetch_target_url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as response:
            if response.status != 200:
                return None
            html_text = response.read().decode('utf-8', errors='ignore')
    except Exception:
        return None

    site_name = parsed.netloc.replace('www.', '').capitalize() or "Web Video"
    title_match = re.search(r'<title[^>]*>(.*?)</title>', html_text, re.IGNORECASE | re.DOTALL)
    parser = MediaTitleParser()
    parser.feed(html_text)
    page_title = (
        parser.social_titles.get("og:title") or parser.social_titles.get("twitter:title")
        or (title_match.group(1) if title_match else site_name)
    )
    page_title = re.sub(r"\s*[|–-]\s*IMDb\s*$", "", unescape(page_title), flags=re.IGNORECASE).strip()
    page_title = re.sub(r'[\r\n\t]+', ' ', page_title)[:240 if is_imdb_video(clean_url) else 80].strip()

    # 1. Next.js / React State JSON Extractor (__NEXT_DATA__)
    next_data_match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html_text, re.DOTALL)
    if next_data_match:
        try:
            next_json = json.loads(next_data_match.group(1))
            if is_imdb_video(clean_url):
                props = next_json.get("props", {}).get("pageProps", {})
                video = props.get("videoEmbedPlaybackData") or props.get("videoPlaybackData", {}).get("video") or {}
                formats = []
                for stream in video.get("playbackURLs") or []:
                    if not isinstance(stream, dict):
                        continue
                    label = (stream.get("displayName") or {}).get("value") or ""
                    height = re.fullmatch(r"(\d{3,4})p", label, re.IGNORECASE)
                    media_url = stream.get("url") or ""
                    parsed_media = urllib.parse.urlparse(media_url)
                    if parsed_media.scheme != "https" or parsed_media.hostname != "imdb-video.media-imdb.com":
                        continue
                    if not parsed_media.path.lower().endswith(".mp4") or not (height or label == "SD"):
                        continue
                    formats.append({
                        "format_id": f"imdb-{label.lower()}", "url": media_url,
                        "height": int(height[1]) if height else 0,
                        "format_note": label, "ext": "mp4", "vcodec": "unknown",
                    })
                if formats:
                    return {
                        "title": page_title, "stream_url": formats[0]["url"],
                        "formats": formats, "is_direct": True, "ext": "mp4", "site_name": site_name,
                    }
            # Recursively search JSON string for m3u8 or mp4 URLs
            json_str = json.dumps(next_json)
            json_urls = re.findall(r'https?://[^\s"\'<>]+\.(?:m3u8|mp4)[^\s"\'<>]*', json_str, re.IGNORECASE)
            if json_urls:
                first_url = json_urls[0]
                ext = "m3u8" if ".m3u8" in first_url.lower() else "mp4"
                return {
                    "title": page_title,
                    "stream_url": first_url,
                    "is_direct": True,
                    "ext": ext,
                    "site_name": site_name
                }
        except Exception:
            pass

    # 2. Search for HLS .m3u8 links
    m3u8_matches = re.findall(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', html_text, re.IGNORECASE)
    if m3u8_matches:
        return {
            "title": page_title,
            "stream_url": m3u8_matches[0],
            "is_direct": True,
            "ext": "m3u8",
            "site_name": site_name
        }

    # 3. Search for direct MP4 links in JS variables or attributes
    mp4_matches = re.findall(r'https?://[^\s"\'<>]+\.mp4[^\s"\'<>]*', html_text, re.IGNORECASE)
    if mp4_matches:
        return {
            "title": page_title,
            "stream_url": mp4_matches[0],
            "is_direct": True,
            "ext": "mp4",
            "site_name": site_name
        }

    # 4. Search for direct HTML5 video / source tags
    source_matches = re.findall(r'<source[^>]+src=["\']([^"\']+)["\']', html_text, re.IGNORECASE)
    video_matches = re.findall(r'<video[^>]+src=["\']([^"\']+)["\']', html_text, re.IGNORECASE)
    all_sources = source_matches + video_matches
    for src in all_sources:
        if src.startswith('//'):
            src = f"{parsed.scheme}:{src}"
        elif src.startswith('/'):
            src = f"{parsed.scheme}://{parsed.netloc}{src}"
        if src.startswith('http'):
            return {
                "title": page_title,
                "stream_url": src,
                "is_direct": True,
                "ext": "mp4",
                "site_name": site_name
            }

    # 5. Search for embedded IFrame video players (StreamTape, FileMoon, MixDrop, Voe, DoodStream, etc.)
    iframe_matches = re.findall(r'<iframe[^>]+src=["\']([^"\']+)["\']', html_text, re.IGNORECASE)
    for iframe_src in iframe_matches:
        if iframe_src.startswith('//'):
            iframe_src = f"{parsed.scheme}:{iframe_src}"
        elif iframe_src.startswith('/'):
            iframe_src = f"{parsed.scheme}://{parsed.netloc}{iframe_src}"
        if any(h in iframe_src.lower() for h in ['streamtape', 'filemoon', 'mixdrop', 'voe', 'dood', 'stream', 'embed', 'player', 'video']):
            return {
                "title": page_title,
                "stream_url": iframe_src,
                "is_iframe": True,
                "ext": "mp4",
                "site_name": site_name
            }

    return None

def format_bytes(size: Optional[float]) -> str:
    if not size or size <= 0:
        return "Unknown size"
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size < 1024.0:
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"

def format_duration(seconds: Optional[float]) -> str:
    if not seconds:
        return "--:--"
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"

def estimate_video_size(height: Optional[int], duration: Optional[float], bitrate: Optional[float] = None) -> str:
    target_height = height or 720
    res_bitrates = {2160: 8000, 1440: 4500, 1080: 2200, 720: 1000, 480: 550, 360: 320, 240: 200, 144: 120}
    closest = min(res_bitrates.keys(), key=lambda k: abs(k - target_height))

    if not duration or duration <= 0:
        default_sizes = {2160: "~ 95 MB", 1440: "~ 55 MB", 1080: "~ 38 MB", 720: "~ 20 MB", 480: "~ 11 MB", 360: "~ 6.5 MB", 240: "~ 4.2 MB", 144: "~ 2.5 MB"}
        return default_sizes.get(closest, "~ 20 MB")

    if bitrate and bitrate > 0:
        bytes_est = (bitrate * 1024 / 8) * duration
        return f"{format_bytes(bytes_est)}"
    
    # Modern efficient video bitrates (H.264/VP9/AV1 + AAC/Opus audio)
    kbps = res_bitrates[closest] + 128
    bytes_est = (kbps * 1024 / 8) * duration
    return f"{format_bytes(bytes_est)}"

def estimate_audio_size(duration: Optional[float], abr: Optional[float] = 320) -> str:
    bitrate = abr or 320
    if not duration or duration <= 0:
        return "~ 7.5 MB" if bitrate >= 300 else ("~ 4.8 MB" if bitrate >= 190 else "~ 3.2 MB")
    bytes_est = (bitrate * 1024 / 8) * duration
    return f"{format_bytes(bytes_est)}"

def save_file_metadata(filename: str, meta: Dict[str, Any]):
    try:
        data = json.loads(METADATA_DB.read_text(encoding="utf-8"))
        data[filename] = meta
        METADATA_DB.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print("Failed to save metadata", e)

def get_file_metadata(filename: str) -> Dict[str, Any]:
    try:
        data = json.loads(METADATA_DB.read_text(encoding="utf-8"))
        return data.get(filename, {})
    except Exception:
        return {}

@app.post("/api/info")
async def get_media_info(payload: InfoRequest):
    import yt_dlp
    url = payload.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL cannot be empty")

    platform = detect_platform(url)
    is_likely_playlist = "list=" in url or "/playlist" in url or "/sets/" in url

    ydl_opts = get_base_ydl_opts()
    ydl_opts.update({
        'extract_flat': 'in_playlist' if is_likely_playlist else False,
        'skip_download': True,
    })

    try:
        loop = asyncio.get_event_loop()
        def extract():
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                return ydl.extract_info(url, download=False)

        info = None
        try:
            info = await loop.run_in_executor(None, extract)
        except Exception as primary_err:
            # Fallback to Deep Web Sniffer if primary yt_dlp extraction failed
            sniffed = sniff_generic_web_media(url)
            if sniffed and sniffed.get("formats"):
                info = {"title": sniffed["title"], "formats": sniffed["formats"], "uploader": sniffed["site_name"]}
            elif sniffed and sniffed.get("stream_url"):
                target_stream = sniffed["stream_url"]
                def extract_sniffed():
                    custom_opts = get_base_ydl_opts()
                    custom_opts.update({
                        'skip_download': True,
                        'http_headers': {
                            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
                            'Referer': url
                        }
                    })
                    with yt_dlp.YoutubeDL(custom_opts) as ydl2:
                        return ydl2.extract_info(target_stream, download=False)
                try:
                    info = await loop.run_in_executor(None, extract_sniffed)
                    if info:
                        fallback_title = sniffed.get("title")
                        if fallback_title and (is_imdb_video(url) or info.get("title") in {"video", "Watch", "index", None, ""}):
                            info["title"] = fallback_title
                except Exception:
                    info = {
                        "title": sniffed.get("title") or "Web Video Stream",
                        "uploader": sniffed.get("site_name") or platform["name"],
                        "formats": [{
                            "format_id": "best",
                            "url": target_stream,
                            "ext": sniffed.get("ext") or "mp4",
                        }],
                    }
            if not info:
                raise primary_err

        if not info:
            raise HTTPException(status_code=400, detail="Unable to extract information from this URL.")

        if '_type' in info and info['_type'] in ['playlist', 'multi_video'] or 'entries' in info:
            entries = list(info.get('entries', []))
            playlist_items = []
            
            for idx, entry in enumerate(entries, 1):
                if not entry:
                    continue
                v_id = entry.get('id') or str(idx)
                v_url = entry.get('url') or entry.get('webpage_url')
                if not v_url and 'id' in entry:
                    v_url = f"https://www.youtube.com/watch?v={entry['id']}"
                
                thumb = entry.get('thumbnail')
                if not thumb and entry.get('thumbnails'):
                    thumb = entry['thumbnails'][-1].get('url')

                dur = entry.get('duration')
                
                playlist_items.append({
                    "id": v_id,
                    "index": idx,
                    "title": entry.get('title') or f"Video #{idx}",
                    "url": v_url or url,
                    "thumbnail": thumb or "https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?w=600&auto=format&fit=crop&q=80",
                    "duration": format_duration(dur),
                    "duration_seconds": dur or 0,
                    "uploader": entry.get('uploader') or info.get('uploader') or platform['name'],
                    "status": "pending",
                    "estimated_size": estimate_video_size(720, dur)
                })

            playlist_id = info.get('id') or uuid.uuid4().hex[:8]

            return {
                "success": True,
                "is_playlist": True,
                "playlist_id": playlist_id,
                "url": url,
                "title": info.get('title') or f"{platform['name']} Playlist",
                "uploader": info.get('uploader') or platform['name'],
                "total_items": len(playlist_items),
                "platform": platform,
                "items": playlist_items,
                "thumbnail": playlist_items[0]['thumbnail'] if playlist_items else ""
            }

        # Single video
        title = unescape(info.get('title') or 'Social Media Video').strip()
        thumbnail = info.get('thumbnail') or (info.get('thumbnails')[-1]['url'] if info.get('thumbnails') else '')
        duration = info.get('duration') or 0
        uploader = info.get('uploader') or info.get('channel') or platform['name']
        description = (info.get('description') or '')[:200]

        formats = info.get('formats', [])
        video_options = []
        if is_imdb_video(url):
            for stream in formats:
                label = re.fullmatch(r"(\d{3,4})p", str(stream.get("format_id") or ""), re.IGNORECASE)
                if label and not stream.get("height"):
                    stream["height"] = int(label[1])

        # Find all available distinct video heights
        available_heights = sorted(
            list({
                f.get('height') for f in formats 
                if f.get('height') and f.get('height') >= 144 and (f.get('vcodec') and f.get('vcodec') != 'none')
            }),
            reverse=True
        )

        if is_imdb_video(url):
            by_quality = {}
            for stream in formats:
                if str(stream.get("format_id") or "").startswith("imdb-"):
                    label = stream["format_note"]
                    by_quality[label] = {
                        "format_id": stream["format_id"], "height": stream["height"],
                        "quality": label, "ext": "mp4", "size": "Size unknown", "is_audio": False,
                    }
            video_options.extend(sorted(by_quality.values(), key=lambda option: option["height"], reverse=True))

        with yt_dlp.YoutubeDL(ydl_opts) as ydl_inst:
            for h in ([] if video_options else available_heights):
                fmt_spec = (
                    f"bestvideo[height={h}][vcodec^=avc1]+bestaudio[acodec^=mp4a]/"
                    f"bestvideo[height={h}][vcodec^=avc1]+bestaudio/"
                    f"bestvideo[height={h}]+bestaudio[acodec^=mp4a]/"
                    f"bestvideo[height={h}]+bestaudio/"
                    f"best[height={h}]/bestvideo[height={h}]"
                )
                try:
                    selector = ydl_inst.build_format_selector(fmt_spec)
                    selected_fmts = list(selector({'formats': formats, 'incomplete_formats': False}))
                except Exception:
                    selected_fmts = []

                if not selected_fmts:
                    continue

                v_stream = selected_fmts[0] if selected_fmts else {}
                actual_h = v_stream.get('height') or h
                fps = v_stream.get('fps')

                res_bitrates = {2160: 8000, 1440: 4500, 1080: 2200, 720: 1000, 480: 550, 360: 320, 240: 200, 144: 120}
                total_bytes = 0
                for sf in selected_fmts:
                    s_bytes = sf.get('filesize') or sf.get('filesize_approx')
                    if not s_bytes and (sf.get('tbr') or sf.get('vbr') or sf.get('abr')) and duration and duration > 0:
                        s_bytes = int(((sf.get('tbr') or sf.get('vbr') or sf.get('abr')) * 1024 / 8) * duration)
                    
                    # If this stream is a video stream and size is still unknown/0, estimate using resolution bitrate
                    if not s_bytes and sf.get('vcodec') and sf.get('vcodec') != 'none':
                        closest_h = min(res_bitrates.keys(), key=lambda k: abs(k - actual_h))
                        kbps = res_bitrates[closest_h]
                        if duration and duration > 0:
                            s_bytes = int((kbps * 1024 / 8) * duration)
                        else:
                            s_bytes = int(kbps * 1024 * 1024 / 8 * 90)

                    # If this stream is an audio-only stream and size is still unknown/0, estimate using standard 128kbps
                    if not s_bytes and sf.get('acodec') and sf.get('acodec') != 'none' and (not sf.get('vcodec') or sf.get('vcodec') == 'none'):
                        if duration and duration > 0:
                            s_bytes = int((128 * 1024 / 8) * duration)
                        else:
                            s_bytes = int(4 * 1024 * 1024)

                    if s_bytes:
                        total_bytes += s_bytes

                if total_bytes <= 0 and duration and duration > 0:
                    closest_h = min(res_bitrates.keys(), key=lambda k: abs(k - actual_h))
                    total_bytes = int(((res_bitrates[closest_h] + 128) * 1024 / 8) * duration)

                if actual_h >= 2160:
                    quality_label = f"4K Ultra HD ({actual_h}p)"
                elif actual_h >= 1440:
                    quality_label = f"2K Quad HD ({actual_h}p)"
                elif actual_h >= 1080:
                    quality_label = f"1080p Full HD"
                elif actual_h >= 720:
                    quality_label = f"720p HD"
                elif actual_h >= 480:
                    quality_label = f"480p SD"
                elif actual_h >= 360:
                    quality_label = f"360p Medium"
                elif actual_h >= 240:
                    quality_label = f"240p Low"
                elif actual_h >= 144:
                    quality_label = f"144p Very Low"
                else:
                    quality_label = f"{actual_h}p"

                if fps and fps >= 50:
                    quality_label += f" {fps}fps"

                size_str = format_bytes(total_bytes) if total_bytes > 0 else estimate_video_size(actual_h, duration)

                if not any(opt['height'] == actual_h for opt in video_options):
                    video_options.append({
                        'format_id': fmt_spec,
                        'height': actual_h,
                        'quality': quality_label,
                        'ext': 'mp4',
                        'size': size_str,
                        'raw_bytes': total_bytes,
                        'is_audio': False
                    })

        # Fallback for progressive / single-stream platforms (Twitter, TikTok, Instagram, etc.)
        if not video_options:
            seen_res = set()
            candidate_formats = sorted(
                [f for f in formats if (f.get('vcodec') and f.get('vcodec') != 'none') or f.get('ext') in ['mp4', 'webm'] or f.get('url')],
                key=lambda x: (
                    1 if any(c in str(x.get('vcodec', '')).lower() for c in ['avc1', 'h264']) else 0,
                    x.get('height') or 0
                ),
                reverse=True
            )
            for f in candidate_formats:
                h = f.get('height') or 0
                key = f"{h}p"
                if key not in seen_res:
                    seen_res.add(key)
                    sz = f.get('filesize') or f.get('filesize_approx') or (int(((f.get('tbr') or f.get('vbr') or 1200) * 1024 / 8) * duration) if duration else 0)
                    if not sz and duration and duration > 0:
                        closest_h = min(res_bitrates.keys(), key=lambda k: abs(k - h))
                        sz = int((res_bitrates[closest_h] * 1024 / 8) * duration)
                    sz_str = format_bytes(sz) if sz > 0 else (estimate_video_size(h, duration) if h else "Size unknown")
                    f_id = f.get('format_id') or 'best'
                    video_options.append({
                        'format_id': f_id,
                        'height': h,
                        'quality': f"{h}p" if h else "Source quality (resolution unknown)",
                        'ext': 'mp4',
                        'size': sz_str,
                        'raw_bytes': sz,
                        'is_audio': False
                    })
            video_options.sort(key=lambda x: x['height'], reverse=True)

        audio_options = [
            {
                "format_id": f"mp3-{rate}",
                "quality": f"MP3 ({rate} kbps)",
                "ext": "mp3",
                "size": estimate_audio_size(duration, rate),
                "is_audio": True,
            }
            for rate in MP3_BITRATES
        ] if (info.get("acodec") not in (None, "none") or any(
            stream.get("acodec") != "none" for stream in formats
        )) else []

        # Check if already downloaded in local library / disk
        existing_file = None
        target_dir = get_download_dir()
        try:
            meta_all = json.loads(METADATA_DB.read_text(encoding="utf-8"))
            for fname, m in meta_all.items():
                if (m.get("url") and m.get("url") == url) or (m.get("title") and m.get("title") == title):
                    fpath = target_dir / fname
                    if fpath.exists() and fpath.is_file() and fpath.stat().st_size > 0:
                        existing_file = {
                            "filename": fname,
                            "title": m.get("title", fname),
                            "size": format_bytes(fpath.stat().st_size),
                            "is_audio": m.get("is_audio", False),
                            "path": str(fpath)
                        }
                        break
        except Exception:
            pass

        if not existing_file:
            safe_title = re.sub(r'[\\/*?:"<>|]', "", title or "UVD_Video")[:50].strip() or "video"
            for fpath in target_dir.glob(f"{safe_title}*.*"):
                if fpath.is_file() and not fpath.name.endswith(".part") and not fpath.name.endswith(".ytdl") and not fpath.name.endswith(".tmp"):
                    if fpath.stat().st_size > 0:
                        existing_file = {
                            "filename": fpath.name,
                            "title": title or fpath.name,
                            "size": format_bytes(fpath.stat().st_size),
                            "is_audio": fpath.suffix.lower() in [".mp3", ".m4a", ".wav", ".aac"],
                            "path": str(fpath)
                        }
                        break

        return {
            "success": True,
            "is_playlist": False,
            "url": url,
            "title": title,
            "thumbnail": thumbnail,
            "duration": format_duration(duration),
            "duration_seconds": duration,
            "uploader": uploader,
            "description": description,
            "platform": platform,
            "video_options": video_options,
            "audio_options": audio_options[:3],
            "webpage_url": info.get('webpage_url', url),
            "already_downloaded": existing_file is not None,
            "existing_file": existing_file
        }

    except Exception as e:
        error_msg = str(e)
        if "This video is unavailable" in error_msg or "Video unavailable" in error_msg:
            raise HTTPException(status_code=400, detail="This video is unavailable on YouTube (Deleted or Unavailable). Please enter a valid active video link.")
        elif "Private video" in error_msg:
            raise HTTPException(status_code=400, detail="This video is Private. Only public or unlisted videos can be downloaded.")
        elif "Sign in to confirm" in error_msg or "not a bot" in error_msg:
            raise HTTPException(status_code=400, detail="YouTube requires verification or authentication to access this video.")
        if "ERROR:" in error_msg:
            error_msg = error_msg.split("ERROR:")[-1].strip()
        raise HTTPException(status_code=400, detail=f"Failed to fetch media: {error_msg}")


# Live background download worker with metadata tracking & resume support
def run_yt_dlp_download(task_id: str, payload: StartDownloadRequest, resuming: bool):
    try:
        download_worker(task_id, resuming=resuming, **payload.dict(exclude={"task_id", "playlist_id", "video_id"}))
    except DownloadInterrupted:
        pass
    except Exception as error:
        with DOWNLOAD_LOCK:
            task = DOWNLOAD_TASKS[task_id]
            if task["status"] not in {"pausing", "cancelled"}:
                task.update(status="error", error=str(error), can_pause=False)
                record_active_task(task_id, task)
    finally:
        with DOWNLOAD_LOCK:
            task = DOWNLOAD_TASKS[task_id]
            if task["status"] == "pausing":
                task.update(status="paused", speed_str="Paused", eta_str="", can_pause=False)
                record_active_task(task_id, task)
            elif task["status"] == "cancelled":
                for partial in partial_files_for(task):
                    try:
                        partial.unlink(missing_ok=True)
                    except OSError:
                        pass
                remove_active_task(task_id)
            LIVE_DOWNLOAD_WORKERS.discard(task_id)


def download_worker(
    task_id: str,
    url: str,
    format_id: str,
    is_audio: bool,
    title: str,
    quality_label: Optional[str] = None,
    thumbnail: Optional[str] = None,
    duration: Optional[str] = None,
    uploader: Optional[str] = None,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
    download_subtitles: Optional[bool] = False,
    resuming: bool = False,
):
    import yt_dlp
    safe_title = re.sub(r'[\\/*?:"<>|]', "", title or "UVD_Video")[:50].strip() or "video"
    url_hash = hashlib.md5(f"{url}_{format_id}_{is_audio}".encode('utf-8')).hexdigest()[:8]
    file_stem = f"{safe_title}_{url_hash}"
    target_dir = get_download_dir()

    task_initial = {
        "task_id": task_id,
        "url": url,
        "format_id": format_id,
        "is_audio": is_audio,
        "title": title or "UVD_Download",
        "quality_label": quality_label or ("MP3 Audio" if is_audio else "HD Video"),
        "thumbnail": thumbnail or "",
        "duration": duration or "",
        "uploader": uploader or "",
        "start_time": start_time,
        "end_time": end_time,
        "download_subtitles": download_subtitles,
        "status": "downloading",
        "percent": 0,
        "percent_str": "0%",
        "downloaded_bytes_str": "0 MB",
        "total_bytes_str": "Calculating...",
        "speed_str": "Starting...",
        "eta_str": "--:--",
        "file_stem": file_stem,
        "filename": "",
        "file_path": "",
        "error": None,
        "updated_at": time.time()
    }
    with DOWNLOAD_LOCK:
        check_download_control(task_id)
        task = DOWNLOAD_TASKS[task_id]
        if resuming:
            for key in ("percent", "percent_str", "downloaded_bytes_str", "total_bytes_str"):
                if key in task:
                    task_initial[key] = task[key]
        task_initial.update(status="starting", can_pause=False)
        task.update(task_initial)
        record_active_task(task_id, task)

    last_disk_sync = [time.time()]

    def progress_hook(d):
        with DOWNLOAD_LOCK:
            check_download_control(task_id)
            update_download_progress(d)

    def update_download_progress(d):
        if d['status'] == 'downloading':
            total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
            downloaded = d.get('downloaded_bytes') or 0
            speed = d.get('speed') or 0
            eta = d.get('eta') or 0
            
            percent = 0
            if total > 0:
                percent = round((downloaded / total) * 100, 1)
            elif '_percent_str' in d:
                clean_p = re.sub(r'\x1b\[[0-9;]*m', '', d['_percent_str']).strip().replace('%', '')
                try:
                    percent = float(clean_p)
                except Exception:
                    percent = 50.0

            update_info = {
                "status": "downloading",
                "can_pause": not (start_time or end_time) and all(
                    protocol in {"http", "https", "http_dash_segments", "m3u8_native"}
                    for protocol in (d.get("info_dict", {}).get("protocol") or "").split("+")
                ),
                "percent": min(percent, 99.0),
                "percent_str": f"{percent}%",
                "downloaded_bytes_str": format_bytes(downloaded),
                "total_bytes_str": format_bytes(total) if total else "Streaming...",
                "speed_str": f"{format_bytes(speed)}/s" if speed else "--",
                "eta_str": format_duration(eta) if eta else "--",
                "updated_at": time.time()
            }
            DOWNLOAD_TASKS[task_id].update(update_info)

            # Persist to disk periodically
            now = time.time()
            if now - last_disk_sync[0] > 1.5:
                last_disk_sync[0] = now
                record_active_task(task_id, DOWNLOAD_TASKS[task_id])

        elif d['status'] == 'finished':
            DOWNLOAD_TASKS[task_id]["status"] = "processing"
            DOWNLOAD_TASKS[task_id]["can_pause"] = False
            DOWNLOAD_TASKS[task_id]["percent"] = 99.0
            DOWNLOAD_TASKS[task_id]["speed_str"] = "Processing & Merging Media..."
            DOWNLOAD_TASKS[task_id]["updated_at"] = time.time()
            record_active_task(task_id, DOWNLOAD_TASKS[task_id])

    ydl_opts = get_base_ydl_opts()
    custom_headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
    }
    if url.startswith('http'):
        p_dom = urllib.parse.urlparse(url)
        if p_dom.netloc:
            custom_headers['Referer'] = f"{p_dom.scheme}://{p_dom.netloc}/"

    ydl_opts.update({
        'outtmpl': str(target_dir / f"{file_stem}.%(ext)s"),
        'progress_hooks': [progress_hook],
        'noplaylist': True,
        'continuedl': True,
        'socket_timeout': 20,
        'noprogress': False,
        'http_headers': custom_headers,
        'allow_unplayable_formats': True,
    })

    # Range Trimming (Start & End Time)
    s_sec = parse_time_str(start_time)
    e_sec = parse_time_str(end_time)
    if s_sec is not None or e_sec is not None:
        def range_func(info_dict, ydl):
            dur = info_dict.get('duration') or float('inf')
            return [{'start_time': s_sec or 0, 'end_time': e_sec or dur}]
        ydl_opts['download_ranges'] = range_func
        ydl_opts['force_keyframes_at_cuts'] = True

    # Subtitles Support
    if download_subtitles:
        ydl_opts.update({
            'writesubtitles': True,
            'writeautomaticsub': True,
            'subtitleslangs': ['hi', 'en', 'en-US', 'hi-IN'],
            'subtitlesformat': 'srt/best',
            'ignoreerrors': True,
        })
        if not is_audio:
            ydl_opts.setdefault('postprocessors', []).append({
                'key': 'FFmpegEmbedSubtitle',
                'already_have_subtitle': False
            })

    # Audio & Video Postprocessors
    if is_audio:
        ydl_opts.update({'format': 'bestaudio/best', 'writethumbnail': True})

        from yt_dlp.postprocessor import EmbedThumbnailPP, FFmpegMetadataPP, FFmpegPostProcessor

        class MP3BitratePP(FFmpegPostProcessor):
            def run(self, info):
                original = Path(info["filepath"])
                output = original.with_suffix(".mp3")
                temp = output.with_suffix(".uvd-temp.mp3")
                try:
                    self.run_ffmpeg(str(original), str(temp), [
                        "-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-ar", "44100",
                        "-b:a", f"{mp3_bitrate(format_id)}k",
                    ])
                    os.replace(temp, output)
                finally:
                    temp.unlink(missing_ok=True)
                info.update(filepath=str(output), ext="mp3")
                return ([] if original == output else [str(original)]), info

    else:
        if format_id == 'best':
            ydl_opts['format'] = 'best[ext=mp4][vcodec^=avc1]/bestvideo[vcodec^=avc1]+bestaudio[acodec^=mp4a]/bestvideo[vcodec^=avc1]+bestaudio/bestvideo+bestaudio/best'
        elif '+bestaudio' in format_id or 'bestvideo' in format_id:
            if 'vcodec' not in format_id and '[height=' not in format_id:
                v_part = format_id.split('+')[0]
                ydl_opts['format'] = f"best[ext=mp4][vcodec^=avc1]/{v_part}[vcodec^=avc1]+bestaudio[acodec^=mp4a]/{v_part}[vcodec^=avc1]+bestaudio/{format_id}/best"
            else:
                ydl_opts['format'] = format_id
        else:
            ydl_opts['format'] = f"{format_id}+bestaudio/{format_id}"
        ydl_opts['merge_output_format'] = 'mp4'
        ydl_opts['postprocessor_args'] = {
            'Merger': ['-c:v', 'copy', '-c:a', 'aac', '-movflags', '+faststart']
        }

    def extract(target_url, options):
        check_download_control(task_id)
        with yt_dlp.YoutubeDL(options) as downloader:
            if is_audio:
                downloader.add_post_processor(MP3BitratePP(downloader))
                downloader.add_post_processor(FFmpegMetadataPP(downloader, add_metadata=True))
                downloader.add_post_processor(EmbedThumbnailPP(downloader))
            result = downloader.extract_info(target_url, download=True)
        check_download_control(task_id)
        return downloader, result

    try:
        if not is_audio and is_imdb_video(url) and format_id.startswith("imdb-"):
            imdb = sniff_generic_web_media(url) or {}
            stream = next((entry for entry in imdb.get("formats", []) if entry["format_id"] == format_id), None)
            if not stream:
                raise RuntimeError("IMDb does not currently list the selected video quality.")
            ydl, res = extract(stream["url"], {**ydl_opts, "format": "best"})
        else:
            ydl, res = extract(url, ydl_opts)
    except DownloadInterrupted:
        raise
    except Exception as error:
        check_download_control(task_id)
        if not is_audio and is_imdb_video(url) and format_id.startswith("imdb-"):
            raise
        message = str(error).lower()
        if "416" in message or "requested range" in message or "range not satisfiable" in message:
            if resuming:
                raise RuntimeError("This source rejected the resume request. The partial download was kept.") from error
            for partial in partial_files_for(task):
                try:
                    partial.unlink(missing_ok=True)
                except OSError:
                    pass
            ydl, res = extract(url, {**ydl_opts, "continuedl": False})
        else:
            sniffed = sniff_generic_web_media(url)
            if not sniffed or not sniffed.get("stream_url"):
                raise
            if not is_audio and "[height=" in format_id:
                direct_format = re.search(r"\[height=(\d+)\]", format_id)
                verified = f"best[height={direct_format[1]}]" if direct_format else format_id
            else:
                verified = "bestaudio/best" if is_audio else format_id
            ydl, res = extract(sniffed["stream_url"], {**ydl_opts, "format": verified})

    if not res:
        raise RuntimeError("Download stream failed.")

    with DOWNLOAD_LOCK:
        check_download_control(task_id)
        task.update(status="processing", can_pause=False)

    downloaded_file = ydl.prepare_filename(res)
    base, _ = os.path.splitext(downloaded_file)
    
    if is_audio:
        actual_file = str(target_dir / f"{file_stem}.mp3")
    else:
        actual_file = base + ".mp4" if os.path.exists(base + ".mp4") else downloaded_file
        # Ensure 100% Android Gallery & iOS compatibility (H.264 + AAC + faststart)
        actual_file = ensure_mobile_compatible_mp4(actual_file)

    final_thumb = thumbnail or res.get('thumbnail') or (res.get('thumbnails')[-1]['url'] if res.get('thumbnails') else '')

    check_download_control(task_id)
    if os.path.exists(actual_file):
        final_name = os.path.basename(actual_file)
        size_final = os.path.getsize(actual_file)
        
        DOWNLOAD_TASKS[task_id].update({
            "status": "completed",
            "can_pause": False,
            "percent": 100,
            "percent_str": "100%",
            "filename": final_name,
            "file_path": str(actual_file),
            "thumbnail": final_thumb,
            "total_bytes_str": format_bytes(size_final),
            "downloaded_bytes_str": format_bytes(size_final),
            "download_url": f"/api/file/{final_name}",
            "updated_at": time.time()
        })

        # Clean up any leftover raw stream chunks (.f251.webm, .f399.mp4, etc.)
        for pf in target_dir.glob(f"{file_stem}*.*"):
            if str(pf.resolve()) != str(Path(actual_file).resolve()):
                if pf.suffix.lower() in [".part", ".ytdl", ".tmp"] or re.search(r'\.f[0-9a-zA-Z_-]+\.(mp4|webm|m4a|mkv)$', pf.name):
                    try:
                        pf.unlink(missing_ok=True)
                    except Exception:
                        pass

        # Save metadata for Downloaded Library display
        save_file_metadata(final_name, {
            "filename": final_name,
            "title": title or res.get('title') or final_name,
            "url": url,
            "channel_url": res.get('channel_url') or res.get('uploader_url') or "",
            "thumbnail": final_thumb,
            "duration": duration or format_duration(res.get('duration')),
            "uploader": uploader or res.get('uploader') or "Creator",
            "size": format_bytes(size_final),
            "is_audio": is_audio,
            "created": time.strftime("%Y-%m-%d %H:%M")
        })
        # Remove from active tasks disk DB
        remove_active_task(task_id)
    else:
        DOWNLOAD_TASKS[task_id]["status"] = "error"
        DOWNLOAD_TASKS[task_id]["error"] = "File generated could not be located."
        record_active_task(task_id, DOWNLOAD_TASKS[task_id])

@app.get("/api/tasks/active")
async def get_active_tasks_endpoint():
    with DOWNLOAD_LOCK:
        tasks = load_active_tasks()
        for tid, task in DOWNLOAD_TASKS.items():
            if task["status"] not in {"completed", "cancelled"}:
                tasks[tid] = task.copy()
        return {"tasks": list(tasks.values())}


def cancel_download_task(task_id: str):
    task = DOWNLOAD_TASKS.get(task_id)
    if not task or task["status"] == "completed":
        return
    task.update(status="cancelled", can_pause=False)
    remove_active_task(task_id)
    if task_id not in LIVE_DOWNLOAD_WORKERS:
        for partial in partial_files_for(task):
            try:
                partial.unlink(missing_ok=True)
            except OSError:
                pass


@app.delete("/api/tasks/{task_id}")
async def delete_active_task_endpoint(task_id: str):
    with DOWNLOAD_LOCK:
        cancel_download_task(task_id)
    return {"success": True, "message": f"Task {task_id} removed"}


@app.post("/api/tasks/cancel-all")
@app.delete("/api/tasks/all")
async def cancel_all_active_tasks_endpoint():
    with DOWNLOAD_LOCK:
        for task_id in DOWNLOAD_TASKS:
            cancel_download_task(task_id)
    return {"success": True, "message": "All active download tasks cancelled"}


def ensure_download_access():
    allowed, reason = auth_system.check_download_allowed()
    if not allowed:
        raise HTTPException(status_code=403, detail=reason)


def queue_download(task_id: str, payload: StartDownloadRequest, background_tasks: BackgroundTasks, resuming: bool):
    task = DOWNLOAD_TASKS.setdefault(task_id, {"task_id": task_id})
    task.update(
        payload.dict(exclude={"task_id"}),
        status="starting", can_pause=False, speed_str="Connecting...", error=None,
    )
    LIVE_DOWNLOAD_WORKERS.add(task_id)
    record_active_task(task_id, task)
    background_tasks.add_task(run_yt_dlp_download, task_id, payload, resuming)
    return {"success": True, "task_id": task_id, "status": task["status"]}


@app.post("/api/start-download")
async def start_download_task(payload: StartDownloadRequest, background_tasks: BackgroundTasks):
    ensure_download_access()
    task_id = payload.task_id or uuid.uuid4().hex[:10]
    with DOWNLOAD_LOCK:
        if task_id in LIVE_DOWNLOAD_WORKERS:
            return {"success": True, "task_id": task_id, "status": DOWNLOAD_TASKS[task_id]["status"]}
        previous = DOWNLOAD_TASKS.get(task_id)
        if previous and previous["status"] == "paused":
            return queue_download(task_id, StartDownloadRequest(**previous), background_tasks, resuming=True)
        return queue_download(task_id, payload, background_tasks, resuming=False)


@app.post("/api/tasks/{task_id}/pause")
async def pause_download_task(task_id: str):
    with DOWNLOAD_LOCK:
        task = DOWNLOAD_TASKS.get(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        if task["status"] in {"pausing", "paused"}:
            return {"status": task["status"]}
        if task["status"] != "downloading" or not task.get("can_pause"):
            raise HTTPException(status_code=409, detail="Pause is unavailable for this download right now.")
        task.update(status="pausing", can_pause=False, speed_str="Pausing...")
        record_active_task(task_id, task)
        return {"status": "pausing"}


@app.post("/api/tasks/{task_id}/resume")
async def resume_download_task(task_id: str, background_tasks: BackgroundTasks):
    ensure_download_access()
    with DOWNLOAD_LOCK:
        task = DOWNLOAD_TASKS.get(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        if task["status"] != "paused" or task_id in LIVE_DOWNLOAD_WORKERS:
            raise HTTPException(status_code=409, detail="This download is not ready to resume.")
        if not task.get("url"):
            raise HTTPException(status_code=409, detail="The original download link is unavailable.")
        return queue_download(task_id, StartDownloadRequest(**task), background_tasks, resuming=True)


@app.get("/api/progress/{task_id}")
async def get_download_progress(task_id: str):
    with DOWNLOAD_LOCK:
        task = DOWNLOAD_TASKS.get(task_id) or load_active_tasks().get(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return task.copy()


# Authentication & 7-Day Trial System
@app.get("/api/auth/status")
async def get_auth_status_endpoint():
    return auth_system.get_auth_status()

@app.post("/api/auth/register")
async def register_user_endpoint(payload: RegisterRequest):
    success, msg, user = auth_system.register_user(payload.name, payload.email, payload.password)
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return {"success": True, "message": msg, "user": user}

@app.post("/api/auth/login")
async def login_user_endpoint(payload: LoginRequest):
    success, msg, user = auth_system.login_user(payload.email, payload.password)
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return {"success": True, "message": msg, "user": user}

@app.post("/api/auth/logout")
async def logout_user_endpoint():
    auth_system.logout_user()
    return {"success": True, "message": "Logged out successfully"}

# Playlist State Persistence
@app.get("/api/playlists")
async def get_saved_playlists():
    try:
        data = json.loads(PLAYLISTS_DB.read_text(encoding="utf-8"))
        return {"playlists": list(data.values())}
    except Exception:
        return {"playlists": []}

@app.post("/api/playlists/save")
async def save_playlist_state(payload: SavePlaylistStateRequest):
    try:
        data = json.loads(PLAYLISTS_DB.read_text(encoding="utf-8"))
        data[payload.playlist_id] = payload.data
        PLAYLISTS_DB.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/playlists/{playlist_id}")
async def delete_saved_playlist(playlist_id: str):
    try:
        data = json.loads(PLAYLISTS_DB.read_text(encoding="utf-8"))
        if playlist_id in data:
            del data[playlist_id]
            PLAYLISTS_DB.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/file")
@app.get("/api/file/{filename}")
async def download_file_direct(filename: Optional[str] = None, req: Request = None):
    import urllib.parse
    target_name = filename
    if not target_name and req:
        target_name = req.query_params.get("filename")
    if not target_name:
        raise HTTPException(status_code=400, detail="Filename required")

    download_dir = get_download_dir()
    file_path = download_dir / target_name
    
    # Fallback search if exact path resolution fails due to URL decoding variances
    if not file_path.exists() or not file_path.is_file():
        for f in download_dir.iterdir():
            if f.is_file() and (f.name == target_name or f.name.strip() == target_name.strip()):
                file_path = f
                break

    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    
    # Ensure MP4 file is universally compatible with Android Gallery and iOS
    if file_path.suffix.lower() == ".mp4":
        file_path = Path(ensure_mobile_compatible_mp4(str(file_path)))
    
    is_audio = file_path.suffix.lower() in [".mp3", ".m4a", ".wav", ".aac", ".opus", ".ogg", ".flac"]
    ascii_clean = re.sub(r'[^\x20-\x7E]', '_', file_path.name)
    encoded = urllib.parse.quote(file_path.name)
    force_download = False
    if req and req.query_params.get("download") in ["1", "true", "yes"]:
        force_download = True
    disp_type = "attachment" if force_download else "inline"
    disposition = f'{disp_type}; filename="{ascii_clean}"; filename*=UTF-8\'\'{encoded}'
    
    return FileResponse(
        path=str(file_path),
        media_type="audio/mpeg" if is_audio else "video/mp4",
        headers={"Content-Disposition": disposition}
    )

@app.post("/api/open-file")
async def open_downloaded_file(payload: Dict[str, str]):
    filename = payload.get("filename")
    if not filename:
        raise HTTPException(status_code=400, detail="Filename missing")
    file_path = get_download_dir() / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File does not exist")
    
    try:
        if sys.platform == "win32":
            os.startfile(str(file_path))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(file_path)])
        else:
            subprocess.Popen(["xdg-open", str(file_path)])
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/show-in-folder")
async def show_in_folder(payload: Dict[str, str]):
    filename = payload.get("filename")
    if not filename:
        raise HTTPException(status_code=400, detail="Filename missing")
    file_path = get_download_dir() / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File does not exist")
    
    try:
        if sys.platform == "win32":
            subprocess.Popen(f'explorer /select,"{file_path}"')
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(file_path)])
        else:
            subprocess.Popen(["xdg-open", str(file_path.parent)])
        return {"success": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/downloads")
@app.delete("/api/downloads/{filename:path}")
@app.post("/api/downloads")
@app.post("/api/downloads/delete")
@app.post("/api/downloads/delete/{filename:path}")
async def delete_downloaded_file(filename: Optional[str] = None, req: Request = None):
    target_name = filename
    if not target_name and req:
        target_name = req.query_params.get("filename")
        if not target_name:
            try:
                body = await req.json()
                target_name = body.get("filename")
            except Exception:
                pass

    if not target_name:
        raise HTTPException(status_code=400, detail="Filename required")

    download_dir = get_download_dir()
    deleted = False

    # 1. Direct path check
    file_path = download_dir / target_name
    if file_path.exists() and file_path.is_file():
        try:
            os.remove(file_path)
            deleted = True
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to delete file: {e}")

    # 2. Iteration match (handles url-decoding / character differences)
    if not deleted:
        for f in download_dir.iterdir():
            if f.is_file() and (f.name == target_name or f.name.strip() == target_name.strip()):
                try:
                    os.remove(f)
                    deleted = True
                    break
                except Exception as e:
                    raise HTTPException(status_code=500, detail=f"Failed to delete file: {e}")

    # Clean leftover partials
    for part_f in download_dir.glob(f"{target_name}*.part"):
        try:
            os.remove(part_f)
        except Exception:
            pass

    # Remove metadata
    try:
        data = json.loads(METADATA_DB.read_text(encoding="utf-8"))
        if target_name in data:
            del data[target_name]
            METADATA_DB.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

    return {"success": True, "message": f"Deleted {target_name}"}

@app.get("/api/downloads")
async def list_local_downloads():
    files = []
    meta_data = {}
    target_dir = get_download_dir()
    try:
        meta_data = json.loads(METADATA_DB.read_text(encoding="utf-8"))
    except Exception:
        pass

    allowed_exts = {".mp4", ".mkv", ".webm", ".avi", ".mov", ".flv", ".mp3", ".m4a", ".wav", ".aac", ".opus", ".ogg", ".flac"}

    for f in target_dir.glob("*.*"):
        if not f.is_file():
            continue
        ext = f.suffix.lower()
        if ext not in allowed_exts:
            continue
        # Skip temporary, unmerged or intermediate stream format chunks (e.g. .f251.webm, .f399.mp4, .compat.mp4)
        if re.search(r'\.f[0-9a-zA-Z_-]+\.(mp4|webm|m4a|mkv)$', f.name):
            continue
        if f.name.endswith(".part") or f.name.endswith(".ytdl") or f.name.endswith(".tmp") or f.name.endswith(".compat.mp4"):
            continue

        stat = f.stat()
        file_meta = meta_data.get(f.name, {})
        files.append({
            "name": f.name,
            "title": file_meta.get("title", f.name),
            "url": file_meta.get("url", ""),
            "channel_url": file_meta.get("channel_url") or file_meta.get("uploader_url") or "",
            "thumbnail": file_meta.get("thumbnail", ""),
            "duration": file_meta.get("duration", ""),
            "uploader": file_meta.get("uploader", ""),
            "size": format_bytes(stat.st_size),
            "created": file_meta.get("created", time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime))),
            "path": str(f),
            "is_audio": ext in [".mp3", ".m4a", ".wav", ".aac", ".opus", ".ogg", ".flac"]
        })
    files.sort(key=lambda x: x["created"], reverse=True)
    return {"downloads": files, "folder": str(target_dir)}

@app.post("/api/open-channel")
async def open_channel_endpoint(payload: Dict[str, Any]):
    channel_url = payload.get("channel_url")
    uploader = payload.get("uploader", "")
    url = payload.get("url", "")

    target_url = ""
    if channel_url and str(channel_url).startswith("http"):
        target_url = str(channel_url).strip()
    elif uploader:
        target_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(str(uploader).strip())}"
    elif url and str(url).startswith("http"):
        target_url = str(url).strip()

    if target_url:
        try:
            if sys.platform == "win32":
                os.startfile(target_url)
            else:
                webbrowser.open(target_url)
            return {"success": True, "url": target_url}
        except Exception as e:
            return {"success": False, "error": str(e), "url": target_url}
    return {"success": False, "message": "No valid channel URL"}

@app.post("/api/open-folder")
async def open_download_folder():
    target_dir = get_download_dir()
    try:
        if sys.platform == "win32":
            os.startfile(str(target_dir))
        else:
            subprocess.Popen(["xdg-open", str(target_dir)])
        return {"success": True, "message": "Folder opened"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/clipboard")
async def get_clipboard_text():
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            CF_UNICODETEXT = 13
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            
            user32.OpenClipboard.argtypes = [wintypes.HWND]
            user32.OpenClipboard.restype = wintypes.BOOL
            user32.GetClipboardData.argtypes = [wintypes.UINT]
            user32.GetClipboardData.restype = wintypes.HANDLE
            user32.CloseClipboard.argtypes = []
            user32.CloseClipboard.restype = wintypes.BOOL
            
            kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
            kernel32.GlobalLock.restype = ctypes.c_void_p
            kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
            kernel32.GlobalUnlock.restype = wintypes.BOOL

            if user32.OpenClipboard(None):
                try:
                    h_data = user32.GetClipboardData(CF_UNICODETEXT)
                    if h_data:
                        p_data = kernel32.GlobalLock(h_data)
                        if p_data:
                            text = ctypes.wstring_at(p_data)
                            kernel32.GlobalUnlock(h_data)
                            return {"text": text}
                finally:
                    user32.CloseClipboard()
    except Exception as e:
        print("Clipboard read error:", e)
    return {"text": ""}

@app.get("/api/settings")
async def get_settings_endpoint():
    return load_settings()

@app.post("/api/settings")
async def update_settings_endpoint(payload: SettingsUpdateRequest):
    current = load_settings()
    if payload.download_dir is not None:
        current["download_dir"] = payload.download_dir
    if payload.auto_clipboard is not None:
        current["auto_clipboard"] = payload.auto_clipboard
    if payload.auto_shutdown is not None:
        current["auto_shutdown"] = payload.auto_shutdown
    if payload.download_subtitles is not None:
        current["download_subtitles"] = payload.download_subtitles
    if payload.auto_check_updates is not None:
        current["auto_check_updates"] = payload.auto_check_updates
    if payload.update_url is not None:
        current["update_url"] = payload.update_url
    save_settings(current)
    return {"success": True, "settings": current}

def parse_version_tuple(v: str):
    nums = re.findall(r'\d+', str(v))
    return [int(n) for n in nums] if nums else [0]

def is_newer_version(latest_ver: str, current_ver: str) -> bool:
    try:
        latest = parse_version_tuple(latest_ver)
        current = parse_version_tuple(current_ver)
        length = max(len(latest), len(current))
        latest += [0] * (length - len(latest))
        current += [0] * (length - len(current))
        return latest > current
    except Exception:
        return False

@app.get("/api/version")
async def get_app_version():
    settings = load_settings()
    return {
        "app_name": APP_NAME,
        "current_version": APP_VERSION,
        "update_url": settings.get("update_url", DEFAULT_UPDATE_URL),
        "auto_check_updates": settings.get("auto_check_updates", True)
    }

@app.post("/api/check-update")
async def check_update_endpoint(payload: Optional[CheckUpdateRequest] = None):
    settings = load_settings()
    target_url = (payload and payload.update_url) or settings.get("update_url") or DEFAULT_UPDATE_URL
    
    import urllib.request
    try:
        req = urllib.request.Request(
            target_url,
            headers={"User-Agent": f"UVD-App/{APP_VERSION}"}
        )
        with urllib.request.urlopen(req, timeout=6) as response:
            if response.status == 200:
                manifest = json.loads(response.read().decode('utf-8'))
                latest_version = str(manifest.get("latest_version", APP_VERSION))
                update_available = is_newer_version(latest_version, APP_VERSION)
                
                return {
                    "success": True,
                    "current_version": APP_VERSION,
                    "latest_version": latest_version,
                    "update_available": update_available,
                    "release_name": manifest.get("release_name", f"UVD v{latest_version}"),
                    "release_date": manifest.get("release_date", ""),
                    "changelog": manifest.get("changelog", []),
                    "download_url": manifest.get("download_url", ""),
                    "mandatory": manifest.get("mandatory", False)
                }
    except Exception as e:
        return {
            "success": False,
            "current_version": APP_VERSION,
            "latest_version": APP_VERSION,
            "update_available": False,
            "message": "You are currently running the latest version or update server is offline.",
            "detail": str(e)
        }

@app.post("/api/open-link")
async def open_link_endpoint(payload: OpenLinkRequest):
    try:
        import webbrowser
        webbrowser.open(payload.url)
        return {"success": True}
    except Exception as e:
        return {"success": False, "detail": str(e)}

@app.post("/api/select-folder")
async def select_folder_dialog_endpoint():
    try:
        selected_path = None
        
        # Method 1: Native PyWebView window dialog (Modern Windows 11/10 File Explorer)
        try:
            import webview
            active_win = None
            if hasattr(webview, 'active_window') and callable(webview.active_window):
                active_win = webview.active_window()
            if not active_win and getattr(webview, 'windows', None):
                active_win = webview.windows[0]
            
            if active_win:
                folder_dialog_type = getattr(getattr(webview, 'FileDialog', None), 'FOLDER', getattr(webview, 'FOLDER_DIALOG', 20))
                res = active_win.create_file_dialog(folder_dialog_type)
                if res:
                    if isinstance(res, (list, tuple)) and len(res) > 0:
                        selected_path = res[0]
                    elif isinstance(res, str):
                        selected_path = res
        except Exception as e:
            print("PyWebView file dialog fallback:", e)

        # Method 2: Modern Windows Open Folder Dialog via hidden background PowerShell process
        if not selected_path:
            ps_code = """
            Add-Type -AssemblyName System.Windows.Forms
            $f = New-Object System.Windows.Forms.OpenFileDialog
            $f.ValidateNames = $false
            $f.CheckFileExists = $false
            $f.CheckPathExists = $true
            $f.FileName = 'Select Folder'
            $f.Title = 'Select Download Directory'
            if ($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
                [System.IO.Path]::GetDirectoryName($f.FileName)
            }
            """
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 0  # SW_HIDE
            
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_code],
                capture_output=True,
                text=True,
                startupinfo=si,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                timeout=45
            )
            out = res.stdout.strip()
            if out and os.path.exists(out):
                selected_path = out

        if selected_path and os.path.exists(selected_path):
            current_settings = load_settings()
            current_settings["download_dir"] = selected_path
            save_settings(current_settings)
            return {"success": True, "download_dir": selected_path}

    except Exception as e:
        print("Folder selection error:", e)
        return {"success": False, "detail": str(e)}

    return {"success": False, "detail": "No folder selected"}

@app.post("/api/system/shutdown")
async def system_shutdown_endpoint(payload: ShutdownRequest):
    try:
        if payload.cancel:
            os.system("shutdown /a")
            return {"success": True, "message": "Shutdown cancelled."}
        else:
            os.system('shutdown /s /t 60 /c "UVD: Downloads complete. PC shutting down in 60 seconds."')
            return {"success": True, "message": "PC will shut down in 60 seconds."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class CookieUploadRequest(BaseModel):
    cookies_text: str

@app.get("/api/cookie-status")
async def get_cookie_status():
    has_cookie = COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0
    return {"has_cookies": has_cookie, "path": str(COOKIES_FILE) if has_cookie else None}

@app.post("/api/upload-cookies")
async def upload_cookies(payload: CookieUploadRequest):
    content = payload.cookies_text.strip()
    if not content:
        raise HTTPException(status_code=400, detail="Cookie content cannot be empty")
    COOKIES_FILE.write_text(content, encoding="utf-8")
    return {"success": True, "message": "Cookies saved successfully!"}

app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")


if __name__ == "__main__":
    import uvicorn
    import sys
    import os
    import threading
    import webview
    
    # Prevent stdout/stderr NoneType errors in PyInstaller --windowed mode
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
        
    def free_port(port: int):
        try:
            out = subprocess.check_output(f'netstat -ano | findstr :{port}', shell=True, text=True)
            for line in out.strip().splitlines():
                parts = line.strip().split()
                if len(parts) >= 5 and f":{port}" in parts[1]:
                    pid = int(parts[-1])
                    if pid > 0 and pid != os.getpid():
                        subprocess.run(f"taskkill /F /PID {pid}", shell=True, capture_output=True)
        except Exception:
            pass

    free_port(8999)

    def start_server():
        # Bind to 0.0.0.0 so Android devices on the same Wi-Fi can connect seamlessly
        uvicorn.run(app, host="0.0.0.0", port=8999, log_config=None)
        
    # Start FastAPI in a background daemon thread so it dies when the window closes
    server_thread = threading.Thread(target=start_server)
    server_thread.daemon = True
    server_thread.start()
    
    # Wait for Uvicorn to start before opening the webview
    import time
    time.sleep(1.5)
    
    # Create the native desktop window using PyWebView
    webview.create_window("UVD - Universal Video Downloader", "http://127.0.0.1:8999", width=1200, height=800, min_size=(800, 600), background_color="#090d16", text_select=True)
    webview.start(debug=False)
