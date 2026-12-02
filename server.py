# 由 Cursor 拉起的 stdio MCP。协议交给 FastMCP，标准输出不写日志。
import base64
import json
import os
import shutil
import subprocess
import tempfile

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

mcp = FastMCP("ffmpeg", mask_error_details=True)


def find_exe(name):
    path = shutil.which(name)
    if not path or not os.path.isfile(path):
        raise ToolError("没有找到 ffmpeg")
    return path


def run_exe(exe, args):
    # 同时取走两边的输出，避免 ffmpeg 把管道写满后卡住。
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    completed = subprocess.run(
        [exe, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
    )
    return completed.returncode, completed.stdout, completed.stderr


def check_format(fmt):
    if fmt not in ("", "h264"):
        raise ToolError("格式参数无效")
    return fmt


@mcp.tool
def probe(path: str, format: str = "") -> str:
    """用 ffprobe 读取格式、流、帧和包，返回 JSON 原文。

    Args:
        path: 本机文件路径。
        format: 留空，或 h264。裸 Annex-B 需要 h264。
    """
    if not path.strip():
        raise ToolError("路径无效")
    fmt = check_format(format)
    if not os.path.isfile(path):
        raise ToolError("无法解析这个文件")
    args = ["-hide_banner", "-loglevel", "error"]
    if fmt:
        args += ["-f", fmt]
    args += [
        "-print_format", "json",
        "-show_format", "-show_streams",
        "-show_frames", "-show_packets",
        "-select_streams", "v:0",
        path,
    ]
    _code, out, _err = run_exe(find_exe("ffprobe"), args)
    text = out.decode("utf-8", "replace").strip()
    if not text.startswith("{"):
        raise ToolError("无法解析这个文件")
    return text


@mcp.tool
def trace_headers(path: str, format: str = "") -> str:
    """用 ffmpeg 的 trace_headers 输出参数集和片头，返回标准错误原文。

    Args:
        path: 本机文件路径。
        format: 留空，或 h264。裸 Annex-B 需要 h264。
    """
    if not path.strip():
        raise ToolError("路径无效")
    fmt = check_format(format)
    if not os.path.isfile(path):
        raise ToolError("无法解析这个文件")
    args = ["-hide_banner", "-loglevel", "info", "-nostdin"]
    if fmt:
        args += ["-f", fmt]
    args += [
        "-i", path,
        "-map", "0:v:0",
        "-c", "copy",
        "-bsf:v", "trace_headers",
        "-f", "null",
        "-",
    ]
    _code, _out, err = run_exe(find_exe("ffmpeg"), args)
    text = err.decode("utf-8", "replace")
    # 参数集打在标准错误里，文件不完整时进程仍会非零退出。原文交给调用方解析。
    if not text.strip():
        raise ToolError("无法解析这个文件")
    return text


@mcp.tool
def decode_frame(path: str, index: int, format: str = "") -> str:
    """把指定解码序号的一帧解成 8 比特 yuv420p，返回字节数和 Base64。

    Args:
        path: 本机文件路径。
        index: 解码序号，从 0 起。
        format: 留空，或 h264。裸 Annex-B 需要 h264。
    """
    if not path.strip():
        raise ToolError("路径无效")
    if index < 0:
        raise ToolError("帧号无效")
    fmt = check_format(format)
    if not os.path.isfile(path):
        raise ToolError("无法解码这一帧")
    fd, out_path = tempfile.mkstemp(prefix="ffmpeg-mcp-", suffix=".yuv")
    os.close(fd)
    try:
        args = ["-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
        if fmt:
            args += ["-f", fmt]
        # 逗号要转义，否则滤镜图会把 eq 的参数切开。
        args += [
            "-i", path,
            "-map", "0:v:0",
            "-vf", "select=eq(n\\,%d)" % index,
            "-fps_mode", "passthrough",
            "-frames:v", "1",
            "-an",
            "-f", "rawvideo",
            "-pix_fmt", "yuv420p",
            out_path,
        ]
        code, _out, _err = run_exe(find_exe("ffmpeg"), args)
        if code != 0 or not os.path.isfile(out_path):
            raise ToolError("无法解码这一帧")
        with open(out_path, "rb") as handle:
            data = handle.read()
        if not data:
            raise ToolError("无法解码这一帧")
        payload = {
            "byteLength": len(data),
            "i420Base64": base64.b64encode(data).decode("ascii"),
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    finally:
        try:
            os.remove(out_path)
        except OSError:
            pass


if __name__ == "__main__":
    mcp.run()
