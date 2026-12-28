from voctogui.lib.streamsource import construct_stream_source, format_srt_uri


def test_format_srt_uri_ipv4_and_hostname():
    assert format_srt_uri('localhost', 11100) == 'srt://localhost:11100'
    assert format_srt_uri('192.0.2.1', 11100) == 'srt://192.0.2.1:11100'


def test_format_srt_uri_ipv6():
    assert format_srt_uri('::1', 11100) == 'srt://[::1]:11100'
    assert format_srt_uri('[::1]', 11100) == 'srt://[::1]:11100'


def test_construct_stream_source_srt():
    pipeline = construct_stream_source('localhost', 11100, 'MIX', True, 20)
    assert 'srtsrc' in pipeline
    assert 'uri=srt://localhost:11100' in pipeline
    assert 'latency=20' in pipeline
    assert 'tcpclientsrc' not in pipeline
    assert 'tsdemux' in pipeline
    assert 'matroskademux' not in pipeline


def test_construct_stream_source_tcp():
    pipeline = construct_stream_source('localhost', 11000, 'MIX', False, 20)
    assert 'tcpclientsrc' in pipeline
    assert 'host=localhost' in pipeline
    assert 'port=11000' in pipeline
    assert 'srtsrc' not in pipeline
    assert 'matroskademux' in pipeline
