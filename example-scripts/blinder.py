#!/usr/bin/env python3
"""Query or set the voctocore blinder status via its control server."""

import argparse
import socket
import sys


def send_command(host: str, port: int, command: str, timeout: float) -> str:
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        with sock.makefile("r", encoding="utf-8") as reader:
            sock.sendall((command + "\n").encode("utf-8"))
            line = reader.readline()
    if not line:
        raise ConnectionError("control server closed the connection without a response")
    return line.strip()


def parse_status(response: str) -> tuple[str, ...]:
    words = response.split()
    if not words:
        raise ValueError("empty response from control server")
    if words[0] == "error":
        raise RuntimeError(response)
    if words[0] != "stream_status":
        raise RuntimeError(f"unexpected response: {response}")
    return tuple(words[1:])


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Query or set the voctocore blinder status."
    )
    parser.add_argument(
        "action",
        nargs="?",
        default="status",
        help="'status' (default), 'live', 'blind <source>', or a blinder source name",
    )
    parser.add_argument(
        "source",
        nargs="?",
        help="blinder source name when using 'blind <source>'",
    )
    parser.add_argument("--host", default="localhost", help="control server host")
    parser.add_argument("--port", type=int, default=9999, help="control server port")
    parser.add_argument(
        "--timeout", type=float, default=5.0, help="socket timeout in seconds"
    )
    args = parser.parse_args()

    if args.action == "status":
        command = "get_stream_status"
    elif args.action == "live":
        command = "set_stream_live"
    elif args.action == "blind":
        if args.source is not None:
            command = f"set_stream_blind {args.source}"
        else:
            parser.error("'blind' requires a source name")
    elif args.source is None:
        command = f"set_stream_blind {args.action}"
    else:
        parser.error("unexpected extra argument")

    try:
        response = send_command(args.host, args.port, command, args.timeout)
        status = parse_status(response)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"blinder: {exc}", file=sys.stderr)
        return 1

    print(" ".join(status))
    return 0


if __name__ == "__main__":
    sys.exit(main())
