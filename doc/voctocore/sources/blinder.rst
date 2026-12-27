Blinder sources
===============

The blinder (formerly "stream blanker") suppresses all live outputs while
keeping the mix recording running. Enable it in the ``[blinder]`` section:

.. code-block:: ini

   [blinder]
   enabled = true

By default the blinder generates a SMPTE test pattern with silence. Customise
it with a ``[source.blinder]`` section using any source kind:

.. code-block:: ini

   [blinder]
   enabled = true

   [source.blinder]
   kind = test
   pattern = black
   volume = 0.0

Multiple video sources
----------------------

You can have several selectable video blinder sources (e.g. "break",
"closed") that share one audio source:

.. code-block:: ini

   [blinder]
   enabled = true
   videos = break,closed

   [source.blinder]
   kind = tcp

   [source.break]
   kind = tcp

   [source.closed]
   kind = tcp

The three sources each listen on their own TCP port (assigned sequentially
from the blinder port range). voctogui shows a button for each video source
so the operator can select which one to display.

Audio mapping
-------------

The ``audio.*`` entries in ``[source.blinder]`` describe the channel layout
of the blinder audio source. They must match the channels the source
actually provides:

.. code-block:: ini

   [source.blinder]
   kind = file
   location = /opt/voc/share/pause-music.mp3
   audio.original = 0+1
   audio.trans1   = 0+1
   audio.trans2   = 0+1

The entries are laid out in order onto the program's audio streams, so the
order must match the program stream order (by default ``original``,
``trans1``, ``trans2``). A stereo file such as ``pause-music.mp3`` only has
channels ``0`` and ``1``; mapping a stream to ``2+3`` or ``4+5`` makes
GStreamer's ``audioconvert`` silently upmix the stereo file to 5.1, which
places a mono center/LFE mix on the second pair and attenuated surround
channels on the third pair. Map every stream to ``0+1`` to play the same
stereo audio on all program streams, or use a multi-channel blinder audio
file that really provides all referenced channels.
