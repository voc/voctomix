#!/usr/bin/env python3
import logging
import gi
import sys

from gi.repository import Gst

gi.require_version('GstController', '1.0')

from vocto.config import VocConfigParser

log = logging.getLogger('video_codecs')

# https://blogs.igalia.com/vjaquez/2016/04/06/gstreamer-vaapi-1-8-the-codec-split/
if Gst.version() < (1, 8):
    vaapi_encoders = {
        'h264': 'vaapiencode_h264',
        'jpeg': 'vaapiencode_jpeg',
        'mpeg2': 'vaapiencode_mpeg2',
    }
else:
    vaapi_encoders = {
        'h264': 'vah264enc i-frames=1 key-int-max=1 rate-control=16',
        'jpeg': 'vaapijpegenc',
        'mpeg2': 'vaapimpeg2enc',
    }

v4l2_encoders = {
    'h264': 'v4l2h264enc',
    'jpeg': 'v4l2jpegenc',
}

cpu_encoders = {
    'jpeg': 'jpegenc',
    'h264': 'x264enc',
}

# Deprecation mpeg2enc, https://gstreamer.freedesktop.org/releases/1.28/
if Gst.version() < (1, 28):
    cpu_encoders['mpeg2'] = 'mpeg2enc'
else:
    cpu_encoders['mpeg2'] = 'avenc_mpeg2video'

if Gst.version() < (1, 8):
    vaapi_decoders = {
        'h264': 'vaapidecode_h264',
        'mpeg2': 'vaapidecode_mpeg2',
    }
else:
    vaapi_decoders = {
        'h264': 'vah264dec',
        'jpeg': 'vaapijpegdec',
        'mpeg2': 'vaapimpeg2dec',
    }

cpu_decoders = {
    'h264': """ video/x-h264
                ! h264parse ! avdec_h264""",
    'jpeg': """ image/jpeg
                ! jpegdec""",
}

# Deprecation mpeg2dec, https://gstreamer.freedesktop.org/releases/1.28/
if Gst.version() < (1, 28):
    cpu_decoders['mpeg2'] = """ video/mpeg,mpegversion=2
        ! mpeg2dec"""
else:
    cpu_decoders['mpeg2'] = """ video/mpeg,mpegversion=2
        ! avdec_mpeg2video"""

videotoolbox_encoders = {
    'h264': 'vtenc_h264 realtime=true allow-frame-reordering=false',
    'h265': 'vtenc_h265 realtime=true allow-frame-reordering=false',
}

videotoolbox_decoders = {
    'h264': """ video/x-h264
                ! h264parse ! vtdec""",
    'h265': """ video/x-hevc
                ! h265parse ! vtdec""",
}


def construct_video_encoder_pipeline(config: VocConfigParser, section: str) -> str:
    encoder = config.getVideoEncoder(section)
    codec, options = config.getVideoCodec(section)
    vcaps = config.getVideoCaps(section)

    pipeline = ""

    if encoder == 'vaapi':
        if codec not in vaapi_encoders:
            log.error("Unknown codec '{}' for video encoder '{}'. Falling back to 'h264'.".format(codec, encoder))
            sys.exit(-1)
        # generate pipeline
        # we can also force a video format here (format=I420) but this breaks scalling at least on Intel HD3000 therefore it currently removed
        pipeline = """  ! capsfilter
                            caps=video/x-raw,interlace-mode=progressive
                        ! vapostproc
                        ! {encoder}
                        """.format(encoder=vaapi_encoders[codec])

    elif encoder == 'v4l2':
        if codec not in v4l2_encoders:
            log.error("Unknown codec '{}' for video encoder '{}'. Falling back to 'h264'.".format(codec, encoder))
            sys.exit(-1)
        pipeline = """  ! capsfilter
                            caps=video/x-raw,interlace-mode=progressive
                        ! {encoder}
                        """.format(encoder=v4l2_encoders[codec])

    elif encoder == "cpu":
        if codec not in cpu_encoders:
            log.error("Unknown codec '{}' for video encoder '{}'.".format(codec, encoder))
            sys.exit(-1)
        # maybe add deinterlacer
        if config.getDeinterlace(section):
            pipeline += """ ! deinterlace
                                mode=interlaced
                        """
        # build rest of the pipeline
        pipeline += """ ! videorate
                        ! videoscale
                        ! {encoder}
                        """.format(encoder=cpu_encoders[codec])

    elif encoder == 'videotoolbox':
        if codec not in videotoolbox_encoders:
            log.error("Unknown codec '{}' for video encoder '{}'.".format(codec, encoder))
            sys.exit(-1)
        pipeline += """ ! videorate
                        ! videoscale
                        ! {encoder}
                        """.format(encoder=videotoolbox_encoders[codec])
    else:
        if encoder is None:
            log.error("No video encoder configured for section '[{}]' (set 'videoencoder' to one of: cpu, vaapi, v4l2, videotoolbox).".format(section))
        else:
            log.error("Unknown video encoder '{}' in section '[{}]' (accepted values: cpu, vaapi, v4l2, videotoolbox).".format(encoder, section))
        sys.exit(-1)

    if options:
        pipeline += """{options}
                        """.format(options='\n'.join(options))

    pipeline += """! {vcaps}
                """.format(vcaps=vcaps)

    if codec == "h264":
        pipeline += """! h264parse"""

    return pipeline


def construct_video_decoder_pipeline(config: VocConfigParser, section: str) -> str:
    decoder = config.getVideoDecoder(section)
    codec, options = config.getVideoCodec(section)
    if decoder == 'vaapi':
        return vaapi_decoders[codec]
    elif decoder == 'cpu':
        return cpu_decoders[codec]
    elif decoder == 'videotoolbox':
        if codec not in videotoolbox_decoders:
            log.error("Unknown codec '{}' for video decoder '{}'.".format(codec, decoder))
            sys.exit(-1)
        return videotoolbox_decoders[codec]
    else:
        if decoder is None:
            log.error("No video decoder configured for section '[{}]' (set 'videodecoder' to one of: cpu, vaapi, videotoolbox).".format(section))
        else:
            log.error("Unknown video decoder '{}' in section '[{}]' (accepted values: cpu, vaapi, videotoolbox).".format(decoder, section))
        exit(-1)
