def format_srt_uri(host: str, port: int) -> str:
    if ':' in host and not host.startswith('['):
        host = '[{}]'.format(host)
    return 'srt://{}:{}'.format(host, port)


def construct_stream_source(host: str, port: int, name: str,
                            use_srt: bool, srt_latency: int) -> str:
    if use_srt:
        return """
            srtsrc
                name=srtsrc-{name}
                uri={uri}
                latency={latency}
            ! matroskademux
                name=demux-{name}
                """.format(name=name,
                           uri=format_srt_uri(host, port),
                           latency=srt_latency)

    return """
        tcpclientsrc
            name=tcpsrc-{name}
            host={host}
            port={port}
            blocksize=1048576
        ! matroskademux
            name=demux-{name}
            """.format(name=name,
                       host=host,
                       port=port)
