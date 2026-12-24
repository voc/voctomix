ALSA sources
============

``kind = alsa`` — captures audio from an ALSA device. This source is
audio-only; pair it with a video-only source such as :doc:`v4l2` or
:doc:`rpicam` when you need both.

Configuration options
---------------------

``device``
   ALSA device name. Default: ``hw:0``.

   Use ``aplay -l`` to list available cards and devices.

   Example: ``hw:1,0``

``provide_clock``
   Let the capture device provide the pipeline clock. Default: ``false``.

   Keep this off so the source follows voctocore's system clock. That is
   what prevents the source from slowly drifting against other audio
   sources in the mixer.

``slave_method``
   How the source follows the pipeline clock when ``provide_clock = false``.
   Default: ``resample``.

   ``resample`` continuously resamples the captured audio to the pipeline
   clock and is the recommended value for a mixer. The other accepted
   values are ``skew``, ``re-timestamp`` and ``none``.

Example
-------

.. code-block:: ini

   [mix]
   sources = cam1,mic

   [source.mic]
   kind = alsa
   device = hw:1,0

.. seealso::
   :ref:`common-source-attributes` for the ``scan`` and ``volume`` attributes that apply to all source kinds.
