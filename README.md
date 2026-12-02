# FFMPEG MCP

A local MCP command that wraps the official `ffmpeg` and `ffprobe` binaries on `PATH`. Cursor launches [server.py](server.py) when a tool is needed and talks JSON-RPC 2.0 over stdio. There is no listening port and no long-running server to start by hand. The script does not interpret H.264; it only runs the three commands below.

## Features

- **Probe** — run `ffprobe` on a local file and return its JSON document unchanged.
- **Header trace** — run `ffmpeg` with the `trace_headers` bitstream filter and return the trace text for the caller to parse.
- **Frame decode** — decode one frame, by decode-order index, to raw 8-bit `yuv420p` and return the byte length plus Base64.

## Architecture

```
Cursor / other MCP client
        │  JSON-RPC 2.0, stdio
        └──► python server.py   (FastMCP, @mcp.tool)
                      │
              ┌───────┴────────┐
              │ ffprobe        │  probe: format/streams/frames/packets
              │ ffmpeg         │  trace_headers, single-frame decode
              └────────────────┘
```

- The process stays up only while the MCP client holds it. Logs stay on stderr so they do not mix with the protocol on stdout.
- A bare Annex-B file is passed with `format` set to `h264`, which becomes `-f h264` before the input. Leave `format` empty for a container such as MP4.
- `initialize` is handled by FastMCP. Tool failures set `isError` and return one short Chinese sentence. FFmpeg logs and stack traces are not returned.

## MCP Tools

| Tool | Required params | Description |
| --- | --- | --- |
| `probe` | `path` | Run `ffprobe` on a local file. Optional `format` is empty or `h264`. Returns the JSON text from ffprobe. |
| `trace_headers` | `path` | Run `trace_headers` on the same kind of input. Returns the trace text from ffmpeg's stderr. |
| `decode_frame` | `path`, `index` | Decode the frame at decode order `index` (from 0). Optional `format` as above. Returns JSON with `byteLength` and `i420Base64`. |

Successful `tools/call` results are `{content:[{type:"text",text}], isError:false}`. For `probe` and `trace_headers`, `text` is the tool's raw output. For `decode_frame`, `text` is a JSON object. Failures return `isError:true` with a short Chinese message such as 「没有找到 ffmpeg」, 「无法解析这个文件」, or 「无法解码这一帧」.

## Project Structure

```
ffmpeg_mcp/
├── .cursor/
│   └── mcp.json          # Command Cursor uses to launch this server
├── server.py             # FastMCP stdio server and the three tools
└── README.md
```

## Prerequisites

- Python 3 that can `import fastmcp` (the command in `.cursor/mcp.json` is that interpreter)
- `ffmpeg.exe` and `ffprobe.exe` on `PATH` (verified with FFmpeg 9.1)
- Cursor, or another MCP client that can launch a stdio server

## Run

Do not start `server.py` yourself. Cursor starts it when the tools are called.

### Register in Cursor

`.cursor/mcp.json` already contains the launch command:

```json
{
  "mcpServers": {
    "ffmpeg": {
      "command": "python",
      "args": ["ffmpeg_mcp\\server.py"]
    }
  }
}
```

Add the same entry in Cursor's MCP settings if this folder is not the workspace that Cursor reads. Reload MCP. The three tools are then available to the agent. No separate process has to be running first.

Call `probe` or `trace_headers` with the file's local `path`. For a raw `.h264` / `.264` elementary stream, also pass `"format": "h264"`. Call `decode_frame` with `path` and `index`.

## How the Tools Run

- **Probe:** `ffprobe -hide_banner -loglevel error -print_format json -show_format -show_streams -show_frames -show_packets -select_streams v:0`. Packets and frames come back together in `packets_and_frames`, distinguished by `type`. The tool returns that JSON text as-is.
- **Trace:** `ffmpeg -hide_banner -loglevel info -nostdin -map 0:v:0 -c copy -bsf:v trace_headers -f null -`. The trace is written to stderr. If that text is non-empty it is returned even when ffmpeg exits non-zero, so the caller can parse an incomplete stream. This server does not parse the trace.
- **Decode:** one frame is selected with `select=eq(n\,index)`, then `-fps_mode passthrough -frames:v 1`, and written to a temporary raw `yuv420p` file rather than stdout. The file is removed after the bytes are encoded as Base64.

## Scope and Limitations

- The server runs only these three commands. It does not accept arbitrary ffmpeg arguments.
- It does not open sessions, build an index, or derive QP, slice trees, or picture metadata. That work belongs to the caller.
- `format` accepts only an empty string or `h264`.
- `decode_frame` always asks ffmpeg for 8-bit `yuv420p`. The byte-count check against width and height is left to the caller.

## Tech Stack

- **Server:** Python, [FastMCP](https://gofastmcp.com/docs/servers/tools) `@mcp.tool`, JSON-RPC 2.0 over stdio
- **Tools:** official `ffmpeg` / `ffprobe` on `PATH`
- **MCP:** stdio transport, registered via `.cursor/mcp.json`
